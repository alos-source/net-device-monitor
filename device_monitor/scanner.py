"""Network discovery (ARP + Ping sweep) and concurrent TCP port scanner for Windows 11."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import ipaddress
import os
import re
import socket
import struct
import subprocess
import time
from typing import Callable

from .models import is_valid_mac, normalize_mac

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

# Matches IPv4 and MAC in `arp -a` output regardless of Windows UI language (English, German, etc.)
ARP_LINE_RE = re.compile(
    r"(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})"
)

# Matches "DHCP-Server . . . : 192.168.108.1" (German) and "DHCP Server . . . : 192.168.1.1" (English)
DHCP_SERVER_LINE_RE = re.compile(
    r"DHCP[-\s]Server[\s.]*:\s*(\d{1,3}(?:\.\d{1,3}){3})",
    re.IGNORECASE,
)

# Matches IPv4 address & subnet mask in German/English `ipconfig /all` output
IPV4_LINE_RE = re.compile(
    r"(?:IPv4[-\s](?:Adresse|Address)|IP[-\s]Address)[\s.]*:\s*(\d{1,3}(?:\.\d{1,3}){3})",
    re.IGNORECASE,
)
SUBNET_MASK_LINE_RE = re.compile(
    r"(?:Subnetzmaske|Subnet\s+Mask)[\s.]*:\s*(\d{1,3}(?:\.\d{1,3}){3})",
    re.IGNORECASE,
)
MAC_HYPHEN_RE = re.compile(r"\b([0-9A-Fa-f]{2}(?:-[0-9A-Fa-f]{2}){5})\b")
VIRTUAL_ADAPTER_TOKENS = (
    "vethernet",
    "hyper-v",
    "wsl",
    "docker",
    "virtualbox",
    "vmware",
    "loopback",
    "npcap",
    "tailscale",
    "zerotier",
    "wireguard",
    "openvpn",
    "tap-windows",
    "bluetooth",
)

DHCP_MAGIC_COOKIE = b"\x63\x82\x53\x63"


def parse_ipconfig_ipv4_adapters(output: str) -> list[dict[str, str]]:
    """
    Parse Windows `ipconfig /all` output (German/English) into active IPv4 adapters.
    Returns dicts with keys: adapter, ip, netmask, subnet, mac, is_virtual ('1'/'0').
    Physical LAN adapters are sorted ahead of virtual/VPN adapters.
    """
    adapters: list[dict[str, str]] = []
    current_name = ""
    current_mac = ""
    current_ip = ""
    current_mask = ""

    def _flush() -> None:
        nonlocal current_ip, current_mask
        if not current_ip:
            return
        try:
            ip_obj = ipaddress.IPv4Address(current_ip)
        except ipaddress.AddressValueError:
            current_ip = ""
            current_mask = ""
            return
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_unspecified:
            current_ip = ""
            current_mask = ""
            return
        mask = current_mask or "255.255.255.0"
        try:
            net = ipaddress.IPv4Network(f"{current_ip}/{mask}", strict=False)
        except ValueError:
            net = ipaddress.IPv4Network(f"{current_ip}/24", strict=False)
        lower_name = current_name.lower()
        is_virt = any(tok in lower_name for tok in VIRTUAL_ADAPTER_TOKENS)
        adapters.append(
            {
                "adapter": current_name.strip().rstrip(":"),
                "ip": current_ip,
                "netmask": mask,
                "subnet": str(net),
                "mac": current_mac,
                "is_virtual": "1" if is_virt else "0",
            }
        )
        current_ip = ""
        current_mask = ""

    for raw_line in output.splitlines():
        if raw_line and not raw_line[0].isspace() and raw_line.rstrip().endswith(":"):
            _flush()
            current_name = raw_line.strip().rstrip(":")
            current_mac = ""
            continue
        mac_m = MAC_HYPHEN_RE.search(raw_line)
        if mac_m and not current_mac and is_valid_mac(mac_m.group(1)):
            current_mac = normalize_mac(mac_m.group(1))
        ip_m = IPV4_LINE_RE.search(raw_line)
        if ip_m:
            if current_ip:
                _flush()
            current_ip = ip_m.group(1)
            continue
        mask_m = SUBNET_MASK_LINE_RE.search(raw_line)
        if mask_m and current_ip:
            current_mask = mask_m.group(1)
            _flush()

    _flush()
    adapters.sort(key=lambda a: (a["is_virtual"] == "1", a["subnet"], a["ip"]))
    return adapters


def list_local_ipv4_adapters() -> list[dict[str, str]]:
    """Query `ipconfig /all` and return all active local IPv4 adapters."""
    try:
        proc = subprocess.run(
            ["ipconfig", "/all"],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        return parse_ipconfig_ipv4_adapters(proc.stdout)
    except Exception:
        return []


def resolve_local_ip_for_network(
    target_network: ipaddress.IPv4Network | None,
    adapters: list[dict[str, str]] | None = None,
    fallback_ip: str = "",
) -> str:
    """
    Find the local adapter IPv4 address belonging to `target_network` so broadcasts
    (WoL, DHCPINFORM) and local host checks bind to the matching network card.
    """
    if target_network is not None:
        source_adapters = adapters if adapters is not None else list_local_ipv4_adapters()
        for adapter in source_adapters:
            try:
                if ipaddress.IPv4Address(adapter["ip"]) in target_network:
                    return adapter["ip"]
            except (KeyError, ipaddress.AddressValueError):
                continue
    if fallback_ip:
        return fallback_ip
    primary_ip, _ = detect_local_ip_and_subnet()
    return primary_ip


def detect_local_ip_and_subnet() -> tuple[str, str]:
    """
    Detect the primary local IPv4 address and its /24 subnet (e.g., ('192.168.1.42', '192.168.1.0/24')).
    """
    local_ip = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            # Does not send packets if unreachable; just asks OS routing table for preferred interface
            s.connect(("10.255.255.255", 1))
            local_ip = s.getsockname()[0]
    except Exception:
        pass

    if not local_ip or local_ip.startswith("127."):
        try:
            hostname = socket.gethostname()
            for addr in socket.gethostbyname_ex(hostname)[2]:
                if not addr.startswith("127.") and not addr.startswith("169.254."):
                    local_ip = addr
                    break
        except Exception:
            pass

    if not local_ip:
        local_ip = "192.168.1.1"

    net = ipaddress.ip_network(f"{local_ip}/24", strict=False)
    return local_ip, str(net)


def get_local_host_mac(local_ip: str) -> str | None:
    """Find the MAC address of the local Windows interface matching `local_ip`."""
    try:
        proc = subprocess.run(
            ["ipconfig", "/all"],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        output = proc.stdout
        # Split by adapter blocks or look for the MAC right before the matching IPv4 line
        current_mac: str | None = None
        mac_re = re.compile(r"\b([0-9A-Fa-f]{2}(?:-[0-9A-Fa-f]{2}){5})\b")
        for line in output.splitlines():
            m = mac_re.search(line)
            if m and is_valid_mac(m.group(1)):
                current_mac = normalize_mac(m.group(1))
            if local_ip in line and current_mac:
                return current_mac
    except Exception:
        pass
    return None


def parse_ipconfig_dhcp_servers(
    output: str,
    target_network: ipaddress.IPv4Network | None = None,
) -> set[str]:
    """Extract all active DHCP server IPv4 addresses reported in `ipconfig /all` output."""
    servers: set[str] = set()
    for line in output.splitlines():
        match = DHCP_SERVER_LINE_RE.search(line)
        if not match:
            continue
        ip_str = match.group(1)
        try:
            ip_obj = ipaddress.IPv4Address(ip_str)
        except ipaddress.AddressValueError:
            continue
        if ip_obj.is_unspecified or ip_obj.is_loopback or ip_obj.is_multicast:
            continue
        if target_network is not None and ip_obj not in target_network:
            continue
        servers.add(ip_str)
    return servers


def get_ipconfig_dhcp_servers(
    target_network: ipaddress.IPv4Network | None = None,
) -> set[str]:
    """Query `ipconfig /all` and return active DHCP server IPs on the target network."""
    try:
        proc = subprocess.run(
            ["ipconfig", "/all"],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        return parse_ipconfig_dhcp_servers(proc.stdout, target_network=target_network)
    except Exception:
        return set()


def build_dhcp_inform_packet(
    local_ip: str,
    local_mac: str | None = None,
    xid: bytes | None = None,
) -> tuple[bytes, bytes]:
    """
    Build a standard RFC 2131 DHCPINFORM (Option 53 = 8) UDP request packet.
    DHCPINFORM safely asks any active DHCP server on the LAN for local configuration
    parameters without requesting or modifying an IP address lease.
    """
    tx_id = xid if (xid and len(xid) == 4) else os.urandom(4)
    try:
        ciaddr = socket.inet_aton(local_ip)
    except OSError:
        ciaddr = b"\x00\x00\x00\x00"

    if local_mac and is_valid_mac(local_mac):
        mac_bytes = bytes.fromhex(normalize_mac(local_mac).replace(":", ""))
    else:
        mac_bytes = b"\x02\x00" + os.urandom(4)
    chaddr = mac_bytes.ljust(16, b"\x00")

    # BOOTP header (236 bytes): op=1 (BOOTREQUEST), htype=1 (Ethernet), hlen=6, hops=0,
    # xid (4B), secs=0 (2B), flags=0x8000 broadcast (2B), ciaddr (4B), yiaddr (4B),
    # siaddr (4B), giaddr (4B), chaddr (16B), sname (64B), file (128B)
    header = (
        struct.pack("!BBBBIHH", 1, 1, 6, 0, int.from_bytes(tx_id, "big"), 0, 0x8000)
        + ciaddr
        + (b"\x00" * 12)
        + chaddr
        + (b"\x00" * 192)
    )
    # DHCP options: Magic Cookie + Option 53 (DHCP Message Type = 8 DHCPINFORM)
    # + Option 55 (Parameter Request List: Subnet Mask=1, Router=3, DNS=6) + End (255)
    options = (
        DHCP_MAGIC_COOKIE
        + b"\x35\x01\x08"
        + b"\x37\x03\x01\x03\x06"
        + b"\xff"
    )
    return header + options, tx_id


def parse_dhcp_reply_server_ip(
    data: bytes,
    expected_xid: bytes,
    sender_ip: str = "",
) -> str | None:
    """
    Parse a BOOTP/DHCP reply (DHCPOFFER=2 or DHCPACK=5) matching `expected_xid`
    and return the DHCP server's IPv4 address (from Option 54, siaddr, or sender_ip).
    """
    if len(data) < 240:
        return None
    # op must be 2 (BOOTREPLY) and transaction ID must match
    if data[0] != 2 or data[4:8] != expected_xid:
        return None
    if data[236:240] != DHCP_MAGIC_COOKIE:
        return None

    siaddr_bytes = data[20:24]
    siaddr = socket.inet_ntoa(siaddr_bytes) if siaddr_bytes != b"\x00\x00\x00\x00" else ""

    # Parse TLV DHCP options starting at byte 240
    idx = 240
    opt54_server_ip = ""
    while idx < len(data):
        opt_code = data[idx]
        if opt_code == 255:  # End option
            break
        if opt_code == 0:  # Pad option
            idx += 1
            continue
        if idx + 1 >= len(data):
            break
        opt_len = data[idx + 1]
        opt_val = data[idx + 2 : idx + 2 + opt_len]
        if opt_code == 54 and opt_len == 4:  # Server Identifier
            opt54_server_ip = socket.inet_ntoa(opt_val)
        idx += 2 + opt_len

    for candidate in (opt54_server_ip, siaddr, sender_ip):
        if candidate and not candidate.startswith("0.") and not candidate.startswith("127."):
            return candidate
    return None


def probe_dhcp_servers_broadcast(
    local_ip: str,
    target_network: ipaddress.IPv4Network | None = None,
    timeout: float = 0.6,
) -> set[str]:
    """
    Actively probe the local network via UDP broadcast (RFC 2131 DHCPINFORM) to discover
    all responding DHCP servers (including potential rogue DHCP servers).
    Gracefully returns an empty set if UDP port 68 cannot be bound.
    """
    servers: set[str] = set()
    if not local_ip or local_ip.startswith("127."):
        return servers

    local_mac = get_local_host_mac(local_ip)
    packet, xid = build_dhcp_inform_packet(local_ip, local_mac)

    broadcast_targets = ["255.255.255.255"]
    if target_network is not None:
        bcast = str(target_network.broadcast_address)
        if bcast not in broadcast_targets:
            broadcast_targets.insert(0, bcast)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(0.2)
            # Bind to DHCP client port 68 to receive replies; if port 68 is held by Windows DHCP
            # client without reuse, fall back to ephemeral port (some routers reply to source port)
            try:
                sock.bind(("", 68))
            except OSError:
                try:
                    sock.bind((local_ip, 0))
                except OSError:
                    return servers

            for target in broadcast_targets:
                try:
                    sock.sendto(packet, (target, 67))
                except OSError:
                    pass

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    data, addr = sock.recvfrom(1500)
                except socket.timeout:
                    continue
                except OSError:
                    break
                srv_ip = parse_dhcp_reply_server_ip(data, xid, sender_ip=addr[0])
                if srv_ip:
                    try:
                        ip_obj = ipaddress.IPv4Address(srv_ip)
                        if target_network is None or ip_obj in target_network:
                            servers.add(srv_ip)
                    except ipaddress.AddressValueError:
                        pass
    except Exception:
        pass
    return servers


def detect_dhcp_servers(
    local_ip: str = "",
    target_network: ipaddress.IPv4Network | None = None,
) -> set[str]:
    """
    Identify active DHCP server IPs on the network by combining:
      1. OS adapter lease info (`ipconfig /all` DHCP-Server entry)
      2. Active UDP `DHCPINFORM` broadcast probe (discovers multiple/rogue DHCP servers)
    """
    if not local_ip:
        local_ip, _ = detect_local_ip_and_subnet()
    servers = get_ipconfig_dhcp_servers(target_network=target_network)
    servers |= probe_dhcp_servers_broadcast(
        local_ip=local_ip,
        target_network=target_network,
        timeout=0.5,
    )
    return servers


PING_LATENCY_RE = re.compile(
    r"(?:time|zeit)\s*([=<])\s*(\d+(?:[.,]\d+)?)\s*ms",
    re.IGNORECASE,
)


def parse_ping_latency_ms(stdout: str) -> float | None:
    """Extract round-trip latency in ms from Windows ping output (EN/DE)."""
    match = PING_LATENCY_RE.search(stdout or "")
    if not match:
        return None
    op, raw_val = match.group(1), match.group(2).replace(",", ".")
    try:
        val = float(raw_val)
    except ValueError:
        return None
    if op == "<" and val <= 1.0:
        return 0.5
    return val


def ping_host_with_latency(ip: str, timeout_ms: int = 300) -> tuple[bool, float | None]:
    """Send a single ICMP echo request and return (is_alive, latency_ms)."""
    try:
        proc = subprocess.run(
            ["ping", "-n", "1", "-w", str(timeout_ms), ip],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=2.0,
            creationflags=CREATE_NO_WINDOW,
        )
        stdout = proc.stdout or ""
        alive = "TTL=" in stdout.upper()
        latency = parse_ping_latency_ms(stdout) if alive else None
        return alive, latency
    except Exception:
        return False, None


def _ping_host(ip: str, timeout_ms: int = 300) -> bool:
    """Send a single ICMP echo request to trigger ARP resolution and check reachability."""
    alive, _latency = ping_host_with_latency(ip, timeout_ms=timeout_ms)
    return alive


def read_arp_table(
    target_network: ipaddress.IPv4Network | None = None,
    raise_on_error: bool = False,
) -> dict[str, str]:
    """
    Parse `arp -a` and return a mapping of {ip_address: normalized_mac}.
    Ignores broadcast, multicast, and invalid MAC addresses.
    """
    ip_to_mac: dict[str, str] = {}
    try:
        proc = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        combined = f"{proc.stdout}\n{proc.stderr}"
        raw_matches = 0
        for line in combined.splitlines():
            match = ARP_LINE_RE.search(line)
            if not match:
                continue
            raw_matches += 1
            ip_str, raw_mac = match.group(1), match.group(2)
            if not is_valid_mac(raw_mac):
                continue
            try:
                ip_obj = ipaddress.IPv4Address(ip_str)
            except ipaddress.AddressValueError:
                continue
            if ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_loopback:
                continue
            if ip_str.endswith(".255") or ip_str.endswith(".0"):
                continue
            if target_network is not None and ip_obj not in target_network:
                continue
            ip_to_mac[ip_str] = normalize_mac(raw_mac)

        if raise_on_error and (proc.returncode != 0 or raw_matches == 0):
            err_detail = combined.strip().splitlines()[-1] if combined.strip() else "ARP empty"
            raise RuntimeError(
                f"ARP-Abfrage fehlgeschlagen ({err_detail}). Bitte Programm außerhalb der Sandbox starten."
            )
    except RuntimeError:
        raise
    except Exception as exc:
        if raise_on_error:
            raise RuntimeError(f"ARP-Abfrage fehlgeschlagen: {exc}") from exc
    return ip_to_mac


def scan_tcp_port(ip: str, port: int, timeout: float = 0.35) -> bool:
    """Return True if TCP `port` on `ip` accepts a connection."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            return sock.connect_ex((ip, port)) == 0
    except Exception:
        return False


def scan_device_ports(ip: str, ports: list[int], timeout: float = 0.35) -> list[int]:
    """Concurrently scan the requested TCP ports on a single host `ip`."""
    if not ports:
        return []
    open_ports: list[int] = []
    max_workers = min(len(ports), 24)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_to_port = {
            pool.submit(scan_tcp_port, ip, port, timeout): port for port in ports
        }
        for fut in as_completed(future_to_port):
            port = future_to_port[fut]
            try:
                if fut.result():
                    open_ports.append(port)
            except Exception:
                pass
    return sorted(open_ports)


def resolve_hostname(ip: str) -> str:
    """Attempt quick reverse DNS resolution for `ip`."""
    try:
        name, _, _ = socket.gethostbyaddr(ip)
        return name
    except Exception:
        return ""


def scan_network(
    subnet_str: str,
    ports: list[int],
    known_ips: list[str] | None = None,
    progress_callback: Callable[[str, float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[dict]:
    """
    Perform a full network discovery and port scan on `subnet_str`:
      1. Ping sweep across all hosts in the subnet to refresh the Windows ARP table.
      2. Read `arp -a` (plus local host interface) to map active MAC -> IP addresses.
      3. Scan configured TCP ports and resolve hostnames for all discovered devices.

    Returns a list of dicts:
      [{"mac": "AA:BB:...", "ip": "192.168.1.10", "hostname": "...", "open_ports": [80, 443]}]
    """
    local_ip, auto_subnet = detect_local_ip_and_subnet()
    target_subnet_str = subnet_str.strip() or auto_subnet
    try:
        network = ipaddress.IPv4Network(target_subnet_str, strict=False)
    except ValueError:
        network = ipaddress.IPv4Network(auto_subnet, strict=False)

    # Cap host list to at most 512 hosts so large prefixes don't hang
    hosts = [str(ip) for ip in list(network.hosts())[:512]]
    if known_ips:
        for kip in known_ips:
            if kip and kip not in hosts:
                hosts.append(kip)

    if progress_callback:
        progress_callback(f"Pinging {len(hosts)} addresses in {network}...", 0.05)

    # Step 1: Concurrent ping sweep to populate/refresh ARP cache & measure latency
    total_hosts = max(1, len(hosts))
    completed_pings = 0
    ip_to_latency: dict[str, float | None] = {}
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = {pool.submit(ping_host_with_latency, ip, 300): ip for ip in hosts}
        for fut in as_completed(futures):
            if cancel_check and cancel_check():
                return []
            ip_addr = futures[fut]
            try:
                alive, latency_ms = fut.result()
                if alive and latency_ms is not None:
                    ip_to_latency[ip_addr] = latency_ms
            except Exception:
                pass
            completed_pings += 1
            if progress_callback and (completed_pings % 20 == 0 or completed_pings == total_hosts):
                frac = 0.05 + 0.45 * (completed_pings / total_hosts)
                progress_callback(
                    f"Discovering devices ({completed_pings}/{total_hosts})...",
                    frac,
                )

    if cancel_check and cancel_check():
        return []

    # Step 2: Read ARP table and detect active DHCP servers for the target network
    if progress_callback:
        progress_callback("Reading Windows ARP table & detecting DHCP servers...", 0.52)

    adapters = list_local_ipv4_adapters()
    scan_local_ip = resolve_local_ip_for_network(
        network, adapters=adapters, fallback_ip=local_ip
    )
    dhcp_servers = detect_dhcp_servers(local_ip=scan_local_ip, target_network=network)
    ip_to_mac = read_arp_table(target_network=network, raise_on_error=True)

    # Also include known_ips from outside the subnet if present in ARP
    if known_ips:
        full_arp = read_arp_table(target_network=None)
        for kip in known_ips:
            if kip in full_arp and kip not in ip_to_mac:
                ip_to_mac[kip] = full_arp[kip]

    # Include the local Windows PC interface that belongs to the target network
    try:
        if ipaddress.IPv4Address(scan_local_ip) in network and scan_local_ip not in ip_to_mac:
            local_mac = next(
                (a["mac"] for a in adapters if a["ip"] == scan_local_ip and a.get("mac")),
                None,
            ) or get_local_host_mac(scan_local_ip)
            if local_mac:
                ip_to_mac[scan_local_ip] = local_mac
    except Exception:
        pass

    # Group by MAC (if a MAC has multiple IPs, prefer the one that responds or the latest)
    mac_to_ip: dict[str, str] = {}
    for ip_str, mac in sorted(
        ip_to_mac.items(), key=lambda item: ipaddress.IPv4Address(item[0])
    ):
        mac_to_ip[mac] = ip_str

    discovered_items = list(mac_to_ip.items())
    total_found = len(discovered_items)
    if total_found == 0:
        if progress_callback:
            progress_callback("Scan finished (0 devices found).", 1.0)
        return []

    # Step 3: Scan ports & resolve hostnames for each discovered device
    results: list[dict] = []

    def _inspect_device(mac: str, ip_str: str) -> dict:
        open_ports = scan_device_ports(ip_str, ports, timeout=0.35)
        hostname = resolve_hostname(ip_str)
        return {
            "mac": mac,
            "ip": ip_str,
            "hostname": hostname,
            "open_ports": open_ports,
            "is_dhcp_server": ip_str in dhcp_servers,
            "latency_ms": ip_to_latency.get(ip_str),
        }

    completed_devs = 0
    with ThreadPoolExecutor(max_workers=min(16, total_found)) as pool:
        fut_map = {
            pool.submit(_inspect_device, mac, ip_str): (mac, ip_str)
            for mac, ip_str in discovered_items
        }
        for fut in as_completed(fut_map):
            if cancel_check and cancel_check():
                return []
            completed_devs += 1
            mac, ip_str = fut_map[fut]
            if progress_callback:
                frac = 0.55 + 0.45 * (completed_devs / total_found)
                progress_callback(
                    f"Scanning ports on {ip_str} ({completed_devs}/{total_found})...",
                    frac,
                )
            try:
                results.append(fut.result())
            except Exception:
                results.append(
                    {
                        "mac": mac,
                        "ip": ip_str,
                        "hostname": "",
                        "open_ports": [],
                        "is_dhcp_server": ip_str in dhcp_servers,
                    }
                )

    results.sort(key=lambda d: ipaddress.IPv4Address(d["ip"]))
    if progress_callback:
        progress_callback(f"Scan complete: {len(results)} active devices found.", 1.0)
    return results


def build_wol_magic_packet(mac: str) -> bytes:
    """
    Build a standard 102-byte Wake-on-LAN (WoL) magic packet:
    6 bytes of 0xFF followed by 16 repetitions of the 6-byte target MAC address.
    """
    norm_mac = normalize_mac(mac)
    mac_bytes = bytes.fromhex(norm_mac.replace(":", ""))
    return b"\xff" * 6 + mac_bytes * 16


def send_wol_magic_packet(
    mac: str,
    ip_hint: str = "",
    subnet_hint: str = "",
    ports: tuple[int, ...] = (9, 7),
) -> list[str]:
    """
    Send a Wake-on-LAN (WoL) UDP magic packet to the target `mac` across local broadcast
    addresses on UDP ports 9 and 7. Returns the list of broadcast destination IPs used.
    """
    packet = build_wol_magic_packet(mac)
    local_ip, auto_subnet = detect_local_ip_and_subnet()

    target_net: ipaddress.IPv4Network | None = None
    broadcast_targets: list[str] = ["255.255.255.255"]
    for net_str in (subnet_hint.strip(), f"{ip_hint.strip()}/24" if ip_hint.strip() else "", auto_subnet):
        if not net_str:
            continue
        try:
            net = ipaddress.IPv4Network(net_str, strict=False)
            if target_net is None:
                target_net = net
            bcast = str(net.broadcast_address)
            if bcast not in broadcast_targets:
                broadcast_targets.insert(0, bcast)
        except ValueError:
            pass

    bind_ip = resolve_local_ip_for_network(target_net, fallback_ip=local_ip)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # Bind to the local adapter IP matching the target subnet so Windows sends WoL out the right NIC
        if bind_ip and not bind_ip.startswith("127."):
            try:
                sock.bind((bind_ip, 0))
            except OSError:
                pass
        for target_ip in broadcast_targets:
            for port in ports:
                try:
                    sock.sendto(packet, (target_ip, port))
                except OSError:
                    pass

    return broadcast_targets



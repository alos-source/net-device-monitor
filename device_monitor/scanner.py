"""Network discovery (ARP + Ping sweep) and concurrent TCP port scanner for Windows 11."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import http.client
import ipaddress
import os
import re
import socket
import ssl
import struct
import subprocess
import time
from typing import Callable
import urllib.parse
import xml.etree.ElementTree as ET

from .models import HTTPS_PORTS, RDP_PORTS, SSH_PORTS, WEB_PORTS, is_valid_mac, normalize_mac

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
DEFAULT_GATEWAY_LABEL_RE = re.compile(
    r"(?:Standardgateway|Default\s+Gateway)[\s.]*:(.*)",
    re.IGNORECASE,
)
IPV4_TOKEN_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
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
    section_start_idx = 0
    expect_gateway_cont = False

    def _assign_gateway(gw_ip: str) -> None:
        try:
            ip_obj = ipaddress.IPv4Address(gw_ip)
            if ip_obj.is_unspecified or ip_obj.is_loopback or ip_obj.is_multicast:
                return
        except ipaddress.AddressValueError:
            return
        for item in adapters[section_start_idx:]:
            if not item.get("gateway_ip"):
                item["gateway_ip"] = gw_ip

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
                "gateway_ip": "",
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
            section_start_idx = len(adapters)
            expect_gateway_cont = False
            continue
        if expect_gateway_cont:
            if ":" not in raw_line or re.match(r"^\s+[0-9a-fA-F:.]+$", raw_line):
                gw_cont = IPV4_TOKEN_RE.search(raw_line)
                if gw_cont:
                    _assign_gateway(gw_cont.group(1))
                    expect_gateway_cont = False
                continue
            expect_gateway_cont = False
        gw_m = DEFAULT_GATEWAY_LABEL_RE.search(raw_line)
        if gw_m:
            _flush()
            gw_ip_m = IPV4_TOKEN_RE.search(gw_m.group(1))
            if gw_ip_m:
                _assign_gateway(gw_ip_m.group(1))
            else:
                # Dual-stack IPv6 gateway on first line, IPv4 gateway may follow on next indented line
                expect_gateway_cont = True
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


def detect_default_gateway_mac(
    adapters: list[dict[str, str]] | None = None,
    target_network: ipaddress.IPv4Network | None = None,
    arp_table: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Return `(gateway_ip, gateway_mac)` for the active default gateway using OS ARP cache (0 packets)."""
    source_adapters = adapters if adapters is not None else list_local_ipv4_adapters()
    gateway_candidates: list[str] = []
    for adapter in source_adapters:
        gw_ip = (adapter.get("gateway_ip") or "").strip()
        if not gw_ip:
            continue
        if target_network is not None:
            try:
                if ipaddress.IPv4Address(gw_ip) not in target_network:
                    continue
            except ipaddress.AddressValueError:
                continue
        if gw_ip not in gateway_candidates:
            gateway_candidates.append(gw_ip)

    if not gateway_candidates:
        return ("", "")

    arp = arp_table if arp_table is not None else read_arp_table(target_network=None)
    for gw_ip in gateway_candidates:
        mac = arp.get(gw_ip, "")
        if mac and is_valid_mac(mac):
            return (gw_ip, normalize_mac(mac))
    return (gateway_candidates[0], "")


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


NETBIOS_NODE_STATUS_QUERY = (
    b"\xa1\x2b"  # Transaction ID
    b"\x00\x00"  # Flags: standard query
    b"\x00\x01"  # Questions: 1
    b"\x00\x00\x00\x00\x00\x00"  # Answer/Auth/Additional RRs: 0
    b"\x20CKAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\x00"  # Wildcard "*" encoded name
    b"\x00\x21"  # Type: NBSTAT (0x0021)
    b"\x00\x01"  # Class: IN
)


def parse_netbios_status_response(data: bytes) -> str:
    """Parse an RFC 1002 NetBIOS NBSTAT response and return the primary unique machine name."""
    if len(data) < 57:
        return ""
    num_names = data[56]
    offset = 57
    fallback_name = ""
    for _ in range(num_names):
        if offset + 18 > len(data):
            break
        raw_name = data[offset : offset + 15]
        suffix = data[offset + 15]
        flags = struct.unpack("!H", data[offset + 16 : offset + 18])[0]
        offset += 18
        is_group = bool(flags & 0x8000)
        if is_group:
            continue
        name = raw_name.decode("ascii", errors="ignore").strip()
        if not name or name.startswith("__"):
            continue
        if suffix == 0x00:  # Workstation Service (primary machine name)
            return name
        if suffix == 0x20 and not fallback_name:  # File Server Service
            fallback_name = name
    return fallback_name


def probe_netbios_name(ip: str, timeout: float = 0.25) -> str:
    """Query NetBIOS Node Status (UDP 137) on `ip` to resolve Windows/Samba hostnames."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(NETBIOS_NODE_STATUS_QUERY, (ip, 137))
            data, _addr = sock.recvfrom(1024)
            return parse_netbios_status_response(data)
    except Exception:
        return ""


_HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_GENERIC_HTTP_TITLES = {
    "index",
    "index of /",
    "home",
    "login",
    "sign in",
    "welcome",
    "redirecting",
    "redirecting...",
    "moved permanently",
    "301 moved permanently",
    "302 found",
    "400 bad request",
    "401 unauthorized",
    "403 forbidden",
    "404 not found",
    "error",
    "document",
    "untitled",
    "anmeldung",
    "startseite",
    "willkommen",
    "weiterleitung",
    "fehler",
}


def extract_http_title(body: str, server_header: str = "") -> str:
    """Extract a clean, non-generic HTML `<title>` (or fallback `Server` banner)."""
    match = _HTML_TITLE_RE.search(body or "")
    if match:
        cleaned = " ".join(html.unescape(match.group(1)).split()).strip()
        if cleaned and cleaned.lower() not in _GENERIC_HTTP_TITLES and len(cleaned) >= 2:
            return cleaned[:80]
    srv = " ".join((server_header or "").split()).strip()
    if srv and srv.lower() not in {"nginx", "apache", "lighttpd", "httpd", "cloudflare"}:
        return srv[:60]
    return ""


def _fetch_http_snippet(ip: str, port: int, use_https: bool, timeout: float = 0.5) -> tuple[str, str]:
    """Fetch up to 8 KB of an HTTP/HTTPS response and return `(body_text, server_header)`."""
    conn: http.client.HTTPConnection | None = None
    try:
        if use_https:
            ctx = ssl._create_unverified_context()
            conn = http.client.HTTPSConnection(ip, port, timeout=timeout, context=ctx)
        else:
            conn = http.client.HTTPConnection(ip, port, timeout=timeout)
        conn.request("GET", "/", headers={"Host": ip, "User-Agent": "DeviceMonitor/1.0", "Connection": "close"})
        resp = conn.getresponse()
        # Follow a single local redirect (e.g. HTTP -> HTTPS or / -> /login)
        if resp.status in (301, 302, 303, 307, 308):
            loc = (resp.getheader("Location") or "").strip()
            server_hdr = resp.getheader("Server") or ""
            resp.read(512)
            if loc:
                parsed = urllib.parse.urlparse(loc)
                target_path = parsed.path or "/"
                if parsed.query:
                    target_path = f"{target_path}?{parsed.query}"
                if not parsed.netloc or parsed.hostname == ip:
                    next_https = parsed.scheme == "https" if parsed.scheme else use_https
                    next_port = parsed.port or (443 if next_https else 80) if parsed.scheme else port
                    conn.close()
                    if next_https:
                        ctx = ssl._create_unverified_context()
                        conn = http.client.HTTPSConnection(ip, next_port, timeout=timeout, context=ctx)
                    else:
                        conn = http.client.HTTPConnection(ip, next_port, timeout=timeout)
                    conn.request("GET", target_path, headers={"Host": ip, "User-Agent": "DeviceMonitor/1.0", "Connection": "close"})
                    resp = conn.getresponse()
                else:
                    return "", server_hdr
        server_hdr = resp.getheader("Server") or ""
        raw = resp.read(8192)
        return raw.decode("utf-8", errors="replace"), server_hdr
    except Exception:
        return "", ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def probe_http_title(ip: str, open_ports: list[int], timeout: float = 0.5) -> str:
    """Probe already-open web ports on `ip` and return the first meaningful HTML `<title>`."""
    web_candidates = [
        p for p in open_ports if p not in RDP_PORTS and p not in SSH_PORTS
    ]
    web_candidates.sort(key=lambda p: (0 if p in WEB_PORTS else 1, p))
    for port in web_candidates[:3]:
        use_https = port in HTTPS_PORTS or str(port).endswith("43")
        body, server_hdr = _fetch_http_snippet(ip, port, use_https=use_https, timeout=timeout)
        title = extract_http_title(body, server_header=server_hdr)
        if title:
            return title
    return ""


def parse_ssdp_xml_description(xml_text: str) -> str:
    """Extract `<friendlyName>` and `<modelName>` from a UPnP device XML description."""
    if not xml_text or "<" not in xml_text:
        return ""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return ""

    friendly = ""
    model = ""
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1].lower()
        text = " ".join((elem.text or "").split()).strip()
        if not text:
            continue
        if tag == "friendlyname" and not friendly:
            friendly = text
        elif tag == "modelname" and not model:
            model = text
        if friendly and model:
            break

    if friendly and model and model.lower() not in friendly.lower():
        return f"{friendly} ({model})"[:80]
    return (friendly or model)[:80]


def _fetch_ssdp_location_info(location_url: str, timeout: float = 0.45) -> str:
    """Fetch a local UPnP XML description URL (capped at 16 KB) and extract its device name."""
    parsed = urllib.parse.urlparse(location_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    conn: http.client.HTTPConnection | None = None
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        if parsed.scheme == "https":
            conn = http.client.HTTPSConnection(
                parsed.hostname, port, timeout=timeout, context=ssl._create_unverified_context()
            )
        else:
            conn = http.client.HTTPConnection(parsed.hostname, port, timeout=timeout)
        conn.request("GET", path, headers={"User-Agent": "DeviceMonitor/1.0", "Connection": "close"})
        resp = conn.getresponse()
        if resp.status != 200:
            return ""
        raw = resp.read(16384)
        return parse_ssdp_xml_description(raw.decode("utf-8", errors="replace"))
    except Exception:
        return ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def discover_ssdp_devices(
    local_ip: str = "",
    target_network: ipaddress.IPv4Network | None = None,
    timeout: float = 0.55,
) -> dict[str, str]:
    """Send a single SSDP/UPnP multicast M-SEARCH (UDP 1900) and map responding IPs to device info."""
    msearch = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        "ST: ssdp:all\r\n\r\n"
    ).encode("ascii")

    ip_locations: dict[str, str] = {}
    ip_servers: dict[str, str] = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.settimeout(0.15)
            if local_ip and not local_ip.startswith("127."):
                try:
                    sock.bind((local_ip, 0))
                except OSError:
                    pass
            sock.sendto(msearch, ("239.255.255.250", 1900))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    data, addr = sock.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    break
                sender_ip = addr[0]
                if target_network is not None:
                    try:
                        if ipaddress.IPv4Address(sender_ip) not in target_network:
                            continue
                    except ipaddress.AddressValueError:
                        continue
                text = data.decode("utf-8", errors="replace")
                for line in text.splitlines():
                    low = line.lower()
                    if low.startswith("location:") and sender_ip not in ip_locations:
                        ip_locations[sender_ip] = line.split(":", 1)[1].strip()
                    elif low.startswith("server:") and sender_ip not in ip_servers:
                        ip_servers[sender_ip] = line.split(":", 1)[1].strip()
    except Exception:
        return {}

    results: dict[str, str] = {}
    if ip_locations:
        with ThreadPoolExecutor(max_workers=min(8, len(ip_locations))) as pool:
            futs = {
                pool.submit(_fetch_ssdp_location_info, url): ip
                for ip, url in ip_locations.items()
            }
            for fut in as_completed(futs):
                ip = futs[fut]
                try:
                    desc = fut.result()
                    if desc:
                        results[ip] = desc
                except Exception:
                    pass

    for ip, srv in ip_servers.items():
        if ip not in results and srv:
            results[ip] = srv[:80]
    return results


def merge_device_info(*parts: str, ssdp_info: str = "", http_title: str = "", mdns_info: str = "") -> str:
    """Combine SSDP/UPnP, mDNS, and HTTP `<title>` snippets into one concise deduplicated string."""
    raw_items = [p for p in (*parts, ssdp_info, mdns_info, http_title) if (p or "").strip()]
    kept: list[str] = []
    for raw in raw_items:
        item = " ".join(raw.split()).strip()
        if not item:
            continue
        low = item.lower()
        if any(low in existing.lower() for existing in kept):
            continue
        # If this new item is a superset of an earlier shorter item, replace it
        replaced = False
        for idx, existing in enumerate(kept):
            if existing.lower() in low:
                kept[idx] = item
                replaced = True
                break
        if not replaced:
            kept.append(item)
    return " · ".join(kept)[:120]


MDNS_SERVICE_QUERIES: tuple[str, ...] = (
    "_http._tcp.local",
    "_ssh._tcp.local",
    "_smb._tcp.local",
    "_airplay._tcp.local",
    "_ipp._tcp.local",
    "_googlecast._tcp.local",
    "_workstation._tcp.local",
    "_device-info._tcp.local",
)


def _encode_dns_name(name: str) -> bytes:
    out = bytearray()
    for label in name.strip(".").split("."):
        encoded = label.encode("utf-8", errors="ignore")[:63]
        if encoded:
            out.append(len(encoded))
            out.extend(encoded)
    out.append(0)
    return bytes(out)


def build_mdns_ptr_query(qname: str) -> bytes:
    """Build an RFC 6762 mDNS PTR query with the QU (unicast-response) bit set."""
    header = struct.pack("!HHHHHH", 0, 0, 1, 0, 0, 0)
    # QTYPE=12 (PTR), QCLASS=0x8001 (IN + QU unicast-response bit)
    question = _encode_dns_name(qname) + struct.pack("!HH", 12, 0x8001)
    return header + question


def _read_dns_name(data: bytes, offset: int) -> tuple[str, int]:
    """Decode a DNS/mDNS domain name with RFC 1035 compression pointer support."""
    labels: list[str] = []
    pos = offset
    end_offset = offset
    jumped = False
    jumps = 0
    length = len(data)

    while pos < length:
        token = data[pos]
        if token == 0:
            if not jumped:
                end_offset = pos + 1
            break
        if (token & 0xC0) == 0xC0:
            if pos + 1 >= length or jumps >= 16:
                end_offset = min(pos + 2, length)
                break
            pointer = ((token & 0x3F) << 8) | data[pos + 1]
            if not jumped:
                end_offset = pos + 2
                jumped = True
            pos = pointer
            jumps += 1
            continue
        pos += 1
        if pos + token > length:
            end_offset = length
            break
        labels.append(data[pos : pos + token].decode("utf-8", errors="replace"))
        pos += token
        if not jumped:
            end_offset = pos

    return ".".join(labels), end_offset


def parse_mdns_response(data: bytes, sender_ip: str = "") -> tuple[dict[str, str], dict[str, str]]:
    """Parse an mDNS response packet and return `(ip_to_hostname, ip_to_info)` mappings."""
    if len(data) < 12:
        return {}, {}
    try:
        _txid, flags, qdcount, ancount, nscount, arcount = struct.unpack("!HHHHHH", data[:12])
    except struct.error:
        return {}, {}
    # Must be a response packet (QR bit 0x8000 set)
    if not (flags & 0x8000):
        return {}, {}

    offset = 12
    for _ in range(qdcount):
        _, offset = _read_dns_name(data, offset)
        offset += 4
        if offset > len(data):
            return {}, {}

    host_to_ip: dict[str, str] = {}
    instance_to_host: dict[str, str] = {}
    instance_to_txt: dict[str, str] = {}
    ptr_instances: list[str] = []

    total_rrs = ancount + nscount + arcount
    for _ in range(total_rrs):
        if offset >= len(data):
            break
        rr_name, offset = _read_dns_name(data, offset)
        if offset + 10 > len(data):
            break
        rr_type, _rr_class, _ttl, rdlength = struct.unpack("!HHIH", data[offset : offset + 10])
        offset += 10
        rdata_end = offset + rdlength
        if rdata_end > len(data):
            break

        if rr_type == 1 and rdlength == 4:  # A record
            ip_str = socket.inet_ntoa(data[offset:rdata_end])
            if rr_name and not ip_str.startswith("127."):
                host_to_ip[rr_name.lower()] = ip_str
        elif rr_type == 12:  # PTR record
            target, _ = _read_dns_name(data, offset)
            if target:
                ptr_instances.append(target)
        elif rr_type == 33 and rdlength >= 6:  # SRV record
            target, _ = _read_dns_name(data, offset + 6)
            if rr_name and target:
                instance_to_host[rr_name.lower()] = target
        elif rr_type == 16:  # TXT record
            txt_pos = offset
            kv: dict[str, str] = {}
            while txt_pos < rdata_end:
                slen = data[txt_pos]
                txt_pos += 1
                if slen == 0 or txt_pos + slen > rdata_end:
                    break
                entry = data[txt_pos : txt_pos + slen].decode("utf-8", errors="replace")
                txt_pos += slen
                if "=" in entry:
                    k, v = entry.split("=", 1)
                    k_low = k.strip().lower()
                    v_clean = v.strip()
                    if v_clean and k_low in {"fn", "md", "ty", "model", "product"}:
                        kv[k_low] = v_clean
            if kv and rr_name:
                friendly = kv.get("fn") or kv.get("ty") or kv.get("product") or ""
                model = kv.get("md") or kv.get("model") or ""
                if friendly and model and model.lower() not in friendly.lower():
                    instance_to_txt[rr_name.lower()] = f"{friendly} ({model})"
                else:
                    instance_to_txt[rr_name.lower()] = friendly or model

        offset = rdata_end

    ip_to_hostname: dict[str, str] = {}
    ip_to_info: dict[str, str] = {}

    for host_low, ip_str in host_to_ip.items():
        if ip_str not in ip_to_hostname:
            ip_to_hostname[ip_str] = host_low

    for inst in set(ptr_instances) | set(instance_to_host.keys()) | set(instance_to_txt.keys()):
        inst_low = inst.lower()
        target_host = instance_to_host.get(inst_low, "")
        ip_str = host_to_ip.get(target_host.lower(), "") if target_host else ""
        if not ip_str and sender_ip and not sender_ip.startswith("127."):
            ip_str = sender_ip
        if not ip_str:
            continue
        if target_host and ip_str not in ip_to_hostname:
            ip_to_hostname[ip_str] = target_host
        info_val = instance_to_txt.get(inst_low, "")
        if not info_val and "._" in inst:
            label = inst.split("._", 1)[0].strip()
            # Strip trailing MAC suffix common in _workstation._tcp (e.g. "server [aa:bb:cc:dd:ee:ff]")
            label = re.sub(r"\s*\[[0-9a-fA-F:]{17}\]$", "", label).strip()
            if label and not label.startswith("_"):
                info_val = label
        if info_val:
            ip_to_info[ip_str] = merge_device_info(ip_to_info.get(ip_str, ""), info_val)

    return ip_to_hostname, ip_to_info


def discover_mdns_devices(
    local_ip: str = "",
    target_network: ipaddress.IPv4Network | None = None,
    timeout: float = 0.55,
) -> tuple[dict[str, str], dict[str, str]]:
    """Send mDNS QU-bit service queries (224.0.0.251:5353) and collect local hostnames & info."""
    ip_to_hostname: dict[str, str] = {}
    ip_to_info: dict[str, str] = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.settimeout(0.15)
            if local_ip and not local_ip.startswith("127."):
                try:
                    sock.bind((local_ip, 0))
                    sock.setsockopt(
                        socket.IPPROTO_IP,
                        socket.IP_MULTICAST_IF,
                        socket.inet_aton(local_ip),
                    )
                except OSError:
                    pass
            for qname in MDNS_SERVICE_QUERIES:
                try:
                    sock.sendto(build_mdns_ptr_query(qname), ("224.0.0.251", 5353))
                except OSError:
                    pass

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                sender_ip = addr[0]
                hosts, infos = parse_mdns_response(data, sender_ip=sender_ip)
                for ip_str, host in hosts.items():
                    if target_network is not None:
                        try:
                            if ipaddress.IPv4Address(ip_str) not in target_network:
                                continue
                        except ipaddress.AddressValueError:
                            continue
                    if ip_str not in ip_to_hostname and host:
                        ip_to_hostname[ip_str] = host
                for ip_str, info in infos.items():
                    if target_network is not None:
                        try:
                            if ipaddress.IPv4Address(ip_str) not in target_network:
                                continue
                        except ipaddress.AddressValueError:
                            continue
                    if info:
                        ip_to_info[ip_str] = merge_device_info(
                            ip_to_info.get(ip_str, ""), info
                        )
    except Exception:
        return {}, {}
    return ip_to_hostname, ip_to_info


def resolve_hostname(ip: str, use_netbios: bool = True) -> str:
    """Attempt quick reverse DNS resolution for `ip`, optionally falling back to NetBIOS (UDP 137)."""
    try:
        name, _, _ = socket.gethostbyaddr(ip)
        if name and name != ip:
            return name
    except Exception:
        pass
    return probe_netbios_name(ip, timeout=0.25) if use_netbios else ""


def scan_network(
    subnet_str: str,
    ports: list[int],
    known_ips: list[str] | None = None,
    progress_callback: Callable[[str, float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    extended_discovery: bool = True,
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
    if extended_discovery:
        with ThreadPoolExecutor(max_workers=3) as meta_pool:
            dhcp_fut = meta_pool.submit(
                detect_dhcp_servers, local_ip=scan_local_ip, target_network=network
            )
            ssdp_fut = meta_pool.submit(
                discover_ssdp_devices, local_ip=scan_local_ip, target_network=network
            )
            mdns_fut = meta_pool.submit(
                discover_mdns_devices, local_ip=scan_local_ip, target_network=network
            )
            ip_to_mac = read_arp_table(target_network=network, raise_on_error=True)
            dhcp_servers = dhcp_fut.result()
            ssdp_info_by_ip = ssdp_fut.result()
            mdns_host_by_ip, mdns_info_by_ip = mdns_fut.result()
    else:
        dhcp_servers = detect_dhcp_servers(local_ip=scan_local_ip, target_network=network)
        ip_to_mac = read_arp_table(target_network=network, raise_on_error=True)
        ssdp_info_by_ip = {}
        mdns_host_by_ip = {}
        mdns_info_by_ip = {}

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
        hostname = resolve_hostname(ip_str, use_netbios=extended_discovery)
        if extended_discovery and not hostname:
            hostname = mdns_host_by_ip.get(ip_str, "")
        http_title = (
            probe_http_title(ip_str, open_ports, timeout=0.45)
            if (extended_discovery and open_ports)
            else ""
        )
        device_info = (
            merge_device_info(
                ssdp_info=ssdp_info_by_ip.get(ip_str, ""),
                mdns_info=mdns_info_by_ip.get(ip_str, ""),
                http_title=http_title,
            )
            if extended_discovery
            else ""
        )
        return {
            "mac": mac,
            "ip": ip_str,
            "hostname": hostname,
            "open_ports": open_ports,
            "is_dhcp_server": ip_str in dhcp_servers,
            "latency_ms": ip_to_latency.get(ip_str),
            "device_info": device_info,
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



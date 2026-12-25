"""Unit tests for models, MAC vendors, scanner/DHCP/WoL, and build metadata."""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import tempfile
import unittest
import unittest.mock

from device_monitor.database import DeviceDatabase
from device_monitor.models import Device, is_valid_mac, normalize_mac, port_to_url
from device_monitor.scanner import (
    ARP_LINE_RE,
    DHCP_MAGIC_COOKIE,
    build_dhcp_inform_packet,
    build_wol_magic_packet,
    parse_dhcp_reply_server_ip,
    parse_ipconfig_dhcp_servers,
)
from device_monitor.vendors import MacVendorDirectory, get_manufacturer


class TestScannerAndModels(unittest.TestCase):
    def test_mac_normalization_and_validation(self) -> None:
        self.assertEqual(normalize_mac("aa-bb-cc-dd-ee-ff"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(normalize_mac("00:11:22:33:44:55"), "00:11:22:33:44:55")
        self.assertEqual(normalize_mac("aabb.ccdd.eeff"), "AA:BB:CC:DD:EE:FF")
        self.assertTrue(is_valid_mac("00-11-32-AA-BB-CC"))
        self.assertFalse(is_valid_mac("FF-FF-FF-FF-FF-FF"))
        self.assertFalse(is_valid_mac("01-00-5e-00-00-fb"))
        self.assertFalse(is_valid_mac("invalid"))


    def test_port_to_url(self) -> None:
        self.assertEqual(port_to_url("192.168.1.10", 80), "http://192.168.1.10")
        self.assertEqual(port_to_url("192.168.1.10", 443), "https://192.168.1.10")
        self.assertEqual(port_to_url("192.168.1.10", 5000), "http://192.168.1.10:5000")
        self.assertEqual(port_to_url("192.168.1.10", 5001), "https://192.168.1.10:5001")
        self.assertEqual(port_to_url("192.168.1.10", 8443), "https://192.168.1.10:8443")
        self.assertEqual(port_to_url("192.168.1.10", 3389), "rdp://192.168.1.10")
        self.assertEqual(port_to_url("192.168.1.10", 22), "ssh://192.168.1.10")


    def test_german_and_english_arp_regex(self) -> None:
        sample_arp = """
Schnittstelle: 192.168.178.25 --- 0xc
  Internetadresse       Physische Adresse     Typ
  192.168.178.1         3c-a6-2f-11-22-33     dynamisch
  192.168.178.10        00-11-32-aa-bb-cc     statisch
  224.0.0.22            01-00-5e-00-00-16     statisch
"""
        found = {}
        net = ipaddress.IPv4Network("192.168.178.0/24")
        for line in sample_arp.splitlines():
            m = ARP_LINE_RE.search(line)
            if m and is_valid_mac(m.group(2)):
                ip_str = m.group(1)
                if ipaddress.IPv4Address(ip_str) in net:
                    found[ip_str] = normalize_mac(m.group(2))

        self.assertEqual(
            found,
            {
                "192.168.178.1": "3C:A6:2F:11:22:33",
                "192.168.178.10": "00:11:32:AA:BB:CC",
            },
        )


    def test_wol_magic_packet(self) -> None:
        pkt = build_wol_magic_packet("00-11-32-aa-bb-cc")
        self.assertEqual(len(pkt), 102)
        self.assertTrue(pkt.startswith(b"\xff" * 6))
        self.assertEqual(pkt[6:], bytes.fromhex("001132AABBCC") * 16)


    def test_mac_vendor_lookup(self) -> None:
        self.assertEqual(get_manufacturer("00:11:32:36:AC:A3"), "Synology Inc.")
        self.assertEqual(get_manufacturer("9C:C7:A6:FE:F8:6B"), "AVM GmbH (FRITZ!Box)")
        self.assertEqual(get_manufacturer("6E:02:87:D5:01:C9"), "Private / Randomized MAC")

        with tempfile.TemporaryDirectory() as tmpdir:
            vfile = Path(tmpdir) / "custom_vendors.json"
            vfile.write_text('{"AA:BB:CC": "Custom Corp"}', encoding="utf-8")
            vdir = MacVendorDirectory(vfile)
            self.assertEqual(vdir.lookup("AA:BB:CC:11:22:33"), "Custom Corp")
            self.assertEqual(vdir.lookup("00:99:88:11:22:33"), "Unknown")


    def test_dhcp_server_detection_and_conflicts(self) -> None:
        sample_ipconfig = """
Drahtlos-LAN-Adapter WLAN:
   DHCP aktiviert. . . . . . . . . . : Ja
   IPv4-Adresse  . . . . . . . . . . : 192.168.108.107(Bevorzugt)
   Standardgateway . . . . . . . . . : 192.168.108.1
   DHCP-Server . . . . . . . . . . . : 192.168.108.1

Ethernet adapter Ethernet 2:
   DHCP Enabled. . . . . . . . . . . : Yes
   DHCP Server . . . . . . . . . . . : 10.0.0.1
"""
        net = ipaddress.IPv4Network("192.168.108.0/24")
        self.assertEqual(
            parse_ipconfig_dhcp_servers(sample_ipconfig, target_network=net),
            {"192.168.108.1"},
        )
        self.assertEqual(
            parse_ipconfig_dhcp_servers(sample_ipconfig, target_network=None),
            {"192.168.108.1", "10.0.0.1"},
        )

        # Verify RFC 2131 DHCPINFORM request and DHCPACK Option 54 reply parsing
        req_pkt, xid = build_dhcp_inform_packet("192.168.108.107", "DC:46:28:31:83:6E")
        self.assertGreaterEqual(len(req_pkt), 244)
        self.assertEqual(req_pkt[0], 1)  # BOOTREQUEST
        self.assertEqual(req_pkt[4:8], xid)

        # Construct a synthetic BOOTREPLY (op=2) with Option 54 (Server Identifier = 192.168.108.99)
        reply_pkt = (
            b"\x02\x01\x06\x00"
            + xid
            + (b"\x00" * 228)
            + DHCP_MAGIC_COOKIE
            + b"\x35\x01\x05"  # Option 53 = DHCPACK (5)
            + b"\x36\x04\xc0\xa8\x6c\x63"  # Option 54 = 192.168.108.99
            + b"\xff"
        )
        self.assertEqual(
            parse_dhcp_reply_server_ip(reply_pkt, xid, sender_ip="192.168.108.99"),
            "192.168.108.99",
        )

        # Verify database DHCP role change & rogue DHCP conflict detection
        with tempfile.TemporaryDirectory() as tmpdir:
            db = DeviceDatabase(Path(tmpdir) / "dhcp_test.json")
            db.upsert_manual_device(mac="CC:BA:BD:99:EA:1E", name="TP-Link Router", ip="192.168.108.1")
            db.upsert_manual_device(mac="9C:C7:A6:FE:F8:6B", name="FritzBox", ip="192.168.108.99")

            # Scan 1: TP-Link is the single active DHCP server
            evts1 = db.apply_scan_results(
                [
                    {
                        "mac": "CC:BA:BD:99:EA:1E",
                        "ip": "192.168.108.1",
                        "hostname": "VX231v",
                        "open_ports": [80, 443],
                        "is_dhcp_server": True,
                    },
                    {
                        "mac": "9C:C7:A6:FE:F8:6B",
                        "ip": "192.168.108.99",
                        "hostname": "fritz.box",
                        "open_ports": [80, 443],
                        "is_dhcp_server": False,
                    },
                ]
            )
            self.assertTrue(db.devices["CC:BA:BD:99:EA:1E"].is_dhcp_server)
            self.assertFalse(db.devices["9C:C7:A6:FE:F8:6B"].is_dhcp_server)
            self.assertIn("DHCP_CHANGED", {e.change_type for e in evts1})

            # Scan 2: Both TP-Link and FritzBox respond as DHCP servers -> DHCP_CONFLICT!
            evts2 = db.apply_scan_results(
                [
                    {
                        "mac": "CC:BA:BD:99:EA:1E",
                        "ip": "192.168.108.1",
                        "hostname": "VX231v",
                        "open_ports": [80, 443],
                        "is_dhcp_server": True,
                    },
                    {
                        "mac": "9C:C7:A6:FE:F8:6B",
                        "ip": "192.168.108.99",
                        "hostname": "fritz.box",
                        "open_ports": [80, 443],
                        "is_dhcp_server": True,
                    },
                ]
            )
            types2 = {e.change_type for e in evts2}
            self.assertIn("DHCP_CHANGED", types2)
            self.assertIn("DHCP_CONFLICT", types2)


    def test_build_info_and_startup_logging(self) -> None:
        from device_monitor.build_info import configure_logging, get_build_info

        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = Path(tmpdir) / "app.log"
            info = get_build_info(tk_version="8.6.13", log_path=log_file)
            self.assertIn(f"v{info.version}", info.status_bar_text)
            self.assertIn("Build ", info.status_bar_text)
            self.assertIn(info.git_commit, info.status_bar_text)
            self.assertIn(info.environment, {"Home", "Lab", "Office"})

            sys_text = info.format_system_info()
            self.assertIn(info.python_version, sys_text)
            self.assertIn(info.build_number, sys_text)
            self.assertIn("8.6.13", sys_text)

            logger = configure_logging(info, log_path=log_file)
            resolved_log = log_file.resolve()
            for handler in list(logger.handlers):
                handler.flush()
                base_filename = getattr(handler, "baseFilename", "")
                if base_filename and Path(base_filename).resolve() == resolved_log:
                    handler.close()
                    logger.removeHandler(handler)

            log_content = log_file.read_text(encoding="utf-8")
            self.assertIn("Startup |", log_content)
            self.assertIn(info.status_bar_text, log_content)
            self.assertIn(f"Python={info.python_version}", log_content)


    def test_build_metadata_generator_and_resource_dir(self) -> None:
        from device_monitor.build_info import APP_DIR, get_resource_dir
        import importlib.util

        self.assertEqual(get_resource_dir(), APP_DIR)

        gen_path = APP_DIR / "scripts" / "generate_build_info.py"
        spec = importlib.util.spec_from_file_location("generate_build_info", gen_path)
        assert spec is not None and spec.loader is not None
        gen_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen_mod)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            # Non-git directory without CI build-number env vars should cleanly fall back to 'dev' and '-local'
            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k not in {"BUILD_NUMBER", "GITHUB_RUN_NUMBER"}
            }
            with unittest.mock.patch.dict(os.environ, clean_env, clear=True):
                info = gen_mod.collect_build_info(repo_root=tmp_path)
            self.assertEqual(info.git_commit, "dev")
            self.assertTrue(info.build_number.endswith("-local"))
            self.assertTrue(info.build_timestamp_utc.endswith("Z"))

            out_file = tmp_path / "_build_info.py"
            gen_mod.write_build_info(out_file, info)
            rendered = out_file.read_text(encoding="utf-8")
            self.assertIn("VERSION = ", rendered)
            self.assertIn("GIT_COMMIT_DISPLAY = ", rendered)
            self.assertIn("BUILD_TIMESTAMP_UTC = ", rendered)

            # Verify app.manifest assemblyIdentity version auto-sync
            manifest_file = tmp_path / "app.manifest"
            manifest_file.write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">\n'
                '  <assemblyIdentity version="0.1.0.0" name="DeviceMonitor.app" />\n'
                "</assembly>\n",
                encoding="utf-8",
            )
            self.assertTrue(gen_mod.sync_app_manifest_version(manifest_file, "0.4.0"))
            self.assertIn('version="0.4.0.0"', manifest_file.read_text(encoding="utf-8"))
            self.assertFalse(gen_mod.sync_app_manifest_version(manifest_file, "0.4.0"))


    def test_multi_nic_adapter_parsing_and_subnet_matching(self) -> None:
        from device_monitor.scanner import (
            parse_ipconfig_ipv4_adapters,
            resolve_local_ip_for_network,
        )

        sample_ipconfig = """
Ethernet-Adapter vEthernet (WSL):
   Physische Adresse . . . . . . . . : 00-15-5D-11-22-33
   IPv4-Adresse  . . . . . . . . . . : 172.24.0.1(Bevorzugt)
   Subnetzmaske  . . . . . . . . . . : 255.255.240.0

Drahtlos-LAN-Adapter WLAN:
   Physische Adresse . . . . . . . . : DC-46-28-31-83-6E
   IPv4-Adresse  . . . . . . . . . . : 192.168.178.25(Bevorzugt)
   Subnetzmaske  . . . . . . . . . . : 255.255.255.0

Ethernet adapter USB Lab NIC:
   Physical Address. . . . . . . . . : AA-BB-CC-11-22-33
   IPv4 Address. . . . . . . . . . . : 10.0.10.5(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
"""
        adapters = parse_ipconfig_ipv4_adapters(sample_ipconfig)
        self.assertEqual(len(adapters), 3)
        # Physical adapters must sort ahead of virtual WSL adapter
        self.assertEqual(adapters[0]["is_virtual"], "0")
        self.assertEqual(adapters[1]["is_virtual"], "0")
        self.assertEqual(adapters[2]["is_virtual"], "1")
        self.assertEqual(adapters[2]["subnet"], "172.24.0.0/20")

        # Subnet matching selects the exact NIC IP for each network
        self.assertEqual(
            resolve_local_ip_for_network(
                ipaddress.IPv4Network("10.0.10.0/24"), adapters=adapters
            ),
            "10.0.10.5",
        )
        self.assertEqual(
            resolve_local_ip_for_network(
                ipaddress.IPv4Network("192.168.178.0/24"), adapters=adapters
            ),
            "192.168.178.25",
        )
        # Remote routed subnet falls back cleanly to fallback_ip
        self.assertEqual(
            resolve_local_ip_for_network(
                ipaddress.IPv4Network("10.99.0.0/24"),
                adapters=adapters,
                fallback_ip="192.168.178.25",
            ),
            "192.168.178.25",
        )

    def test_ping_latency_parsing_en_and_de(self) -> None:
        from device_monitor.scanner import parse_ping_latency_ms

        self.assertEqual(
            parse_ping_latency_ms("Reply from 192.168.178.1: bytes=32 time=4ms TTL=64"),
            4.0,
        )
        self.assertEqual(
            parse_ping_latency_ms("Reply from 192.168.178.1: bytes=32 time<1ms TTL=64"),
            0.5,
        )
        self.assertEqual(
            parse_ping_latency_ms("Antwort von 192.168.178.1: Bytes=32 Zeit=12ms TTL=64"),
            12.0,
        )
        self.assertEqual(
            parse_ping_latency_ms("Antwort von 192.168.178.1: Bytes=32 Zeit<1ms TTL=64"),
            0.5,
        )
        self.assertIsNone(parse_ping_latency_ms("Request timed out."))
        self.assertIsNone(parse_ping_latency_ms("Zeitüberschreitung der Anforderung."))

    def test_windows_version_info_and_update_semver_comparison(self) -> None:
        import importlib.util
        from device_monitor.build_info import APP_DIR
        from device_monitor.views.about_view import is_newer_version, parse_version_tuple

        self.assertEqual(parse_version_tuple("v0.5.0"), (0, 5, 0))
        self.assertEqual(parse_version_tuple("1.2.3-rc1"), (1, 2, 3))
        self.assertTrue(is_newer_version("v0.6.0", "0.5.0"))
        self.assertTrue(is_newer_version("1.0.0", "0.9.9"))
        self.assertFalse(is_newer_version("v0.5.0", "0.5.0"))
        self.assertFalse(is_newer_version("0.4.9", "0.5.0"))

        gen_path = APP_DIR / "scripts" / "generate_build_info.py"
        spec = importlib.util.spec_from_file_location("generate_build_info_vinfo", gen_path)
        assert spec is not None and spec.loader is not None
        gen_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen_mod)

        info = gen_mod.BuildInfo(
            version="0.5.0",
            build_number="2026.12.23.1",
            git_commit="abc1234",
            is_dirty=False,
            build_timestamp_utc="2026-12-23T20:00:00Z",
        )
        rendered = gen_mod.render_windows_version_info(info)
        self.assertIn("VSVersionInfo(", rendered)
        self.assertIn("filevers=(0, 5, 0, 0)", rendered)
        self.assertIn("StringStruct('ProductName', 'Network Device Monitor')", rendered)
        self.assertIn("StringStruct('OriginalFilename', 'DeviceMonitor.exe')", rendered)

    def test_netbios_ssdp_and_http_title_discovery_parsers(self) -> None:
        from device_monitor.scanner import (
            extract_http_title,
            merge_device_info,
            parse_netbios_status_response,
            parse_ssdp_xml_description,
        )

        # 1. RFC 1002 NetBIOS NBSTAT response with a group name (skipped) + unique workstation name
        header = b"\x00" * 56 + bytes([2])
        group_entry = b"WORKGROUP      " + bytes([0x00]) + b"\x84\x00"  # Group bit set
        host_entry = b"SYNOLOGY-NAS   " + bytes([0x00]) + b"\x04\x00"   # Unique workstation
        self.assertEqual(
            parse_netbios_status_response(header + group_entry + host_entry),
            "SYNOLOGY-NAS",
        )

        # 2. HTTP <title> extraction & generic title filtering
        self.assertEqual(
            extract_http_title("<html><head><title>FRITZ!Box &amp; NAS</title></head></html>"),
            "FRITZ!Box & NAS",
        )
        self.assertEqual(
            extract_http_title("<html><title>404 Not Found</title></html>", server_header="nginx"),
            "",
        )
        self.assertEqual(
            extract_http_title("<html><title>Login</title></html>", server_header="Synology-DSM"),
            "Synology-DSM",
        )

        # 3. SSDP / UPnP XML description parser (with XML namespace)
        sample_xml = """<?xml version="1.0"?>
        <root xmlns="urn:schemas-upnp-org:device-1-0">
          <device>
            <friendlyName>Living Room TV</friendlyName>
            <modelName>QN90B</modelName>
          </device>
        </root>"""
        self.assertEqual(parse_ssdp_xml_description(sample_xml), "Living Room TV (QN90B)")

        # 4. Merge & Device.display_name fallback
        self.assertEqual(merge_device_info("FRITZ!Box 7590", "FRITZ!Box"), "FRITZ!Box 7590")
        self.assertEqual(
            merge_device_info("Proxmox Host", "Proxmox VE"),
            "Proxmox Host · Proxmox VE",
        )
        dev = Device(mac="AA:BB:CC:11:22:33", device_info="FRITZ!Box 7590")
        self.assertEqual(dev.display_name, "(FRITZ!Box 7590)")

    def test_mdns_query_and_response_parser(self) -> None:
        import socket
        import struct
        from device_monitor.scanner import (
            _encode_dns_name,
            build_mdns_ptr_query,
            parse_mdns_response,
        )

        # Verify QU (unicast-response) bit 0x8001 is set in mDNS PTR query
        query = build_mdns_ptr_query("_googlecast._tcp.local")
        self.assertGreater(len(query), 16)
        qtype, qclass = struct.unpack("!HH", query[-4:])
        self.assertEqual(qtype, 12)
        self.assertEqual(qclass, 0x8001)

        # Build a synthetic mDNS response with SRV + TXT (fn/md) + A records
        header = struct.pack("!HHHHHH", 0, 0x8400, 0, 3, 0, 0)
        inst_name = _encode_dns_name("Kitchen-Cast._googlecast._tcp.local")
        host_name = _encode_dns_name("chromecast-kitchen.local")

        srv_rdata = struct.pack("!HHH", 0, 0, 8009) + host_name
        srv_rr = inst_name + struct.pack("!HHIH", 33, 1, 120, len(srv_rdata)) + srv_rdata

        txt_items = [b"fn=Kitchen Speaker", b"md=Nest Mini"]
        txt_rdata = b"".join(bytes([len(x)]) + x for x in txt_items)
        txt_rr = inst_name + struct.pack("!HHIH", 16, 1, 120, len(txt_rdata)) + txt_rdata

        a_rdata = socket.inet_aton("192.168.100.77")
        a_rr = host_name + struct.pack("!HHIH", 1, 1, 120, 4) + a_rdata

        hosts, infos = parse_mdns_response(header + srv_rr + txt_rr + a_rr)
        self.assertEqual(hosts.get("192.168.100.77"), "chromecast-kitchen.local")
        self.assertEqual(infos.get("192.168.100.77"), "Kitchen Speaker (Nest Mini)")

    def test_default_gateway_mac_parsing_and_identical_subnet_matching(self) -> None:
        from device_monitor.database import (
            DeviceDatabase,
            find_environment_for_subnet,
            get_db_path_for_environment,
        )
        from device_monitor.scanner import (
            detect_default_gateway_mac,
            parse_ipconfig_ipv4_adapters,
        )

        # Dual-stack German ipconfig output (IPv6 link-local gateway + IPv4 on continuation line)
        sample_ipconfig = """
Drahtlos-LAN-Adapter WLAN:
   Physische Adresse . . . . . . . . : DC-46-28-31-83-6E
   IPv4-Adresse  . . . . . . . . . . : 192.168.178.42(Bevorzugt)
   Subnetzmaske  . . . . . . . . . . : 255.255.255.0
   Standardgateway . . . . . . . . . : fe80::c225:06ff:fe11:2233%12
                                       192.168.178.1
"""
        adapters = parse_ipconfig_ipv4_adapters(sample_ipconfig)
        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0]["gateway_ip"], "192.168.178.1")

        gw_ip, gw_mac = detect_default_gateway_mac(
            adapters=adapters,
            arp_table={"192.168.178.1": "C0:25:06:11:22:33"},
        )
        self.assertEqual((gw_ip, gw_mac), ("192.168.178.1", "C0:25:06:11:22:33"))

        # Two environments sharing identical 192.168.178.0/24 subnet, distinguished by gateway MAC
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            home_db = DeviceDatabase(get_db_path_for_environment("Home", base_dir=base))
            home_db.settings.subnet = "192.168.178.0/24"
            home_db.settings.gateway_mac = "C0:25:06:11:22:33"
            home_db.save()

            lab_db = DeviceDatabase(get_db_path_for_environment("Lab", base_dir=base))
            lab_db.settings.subnet = "192.168.178.0/24"
            lab_db.settings.gateway_mac = "9C:C7:A6:99:88:77"
            lab_db.save()

            self.assertEqual(
                find_environment_for_subnet(
                    "192.168.178.0/24",
                    base_dir=base,
                    gateway_mac="9C:C7:A6:99:88:77",
                ),
                "Lab",
            )
            self.assertEqual(
                find_environment_for_subnet(
                    "192.168.178.0/24",
                    base_dir=base,
                    gateway_mac="C0:25:06:11:22:33",
                ),
                "Home",
            )
            # Unknown router MAC on 192.168.178.0/24 must NOT falsely match Home or Lab
            self.assertIsNone(
                find_environment_for_subnet(
                    "192.168.178.0/24",
                    base_dir=base,
                    gateway_mac="AA:BB:CC:DD:EE:FF",
                )
            )


if __name__ == "__main__":
    unittest.main()

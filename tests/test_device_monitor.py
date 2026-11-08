"""Unit tests for the Network Device Monitor."""

from __future__ import annotations

import ipaddress
from pathlib import Path
import tempfile
import unittest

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


class TestDeviceMonitor(unittest.TestCase):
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

    def test_database_and_change_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "test_devices.json"
            db = DeviceDatabase(db_file)

            # 1. Manually add a device by MAC and Device-Name
            dev = db.upsert_manual_device(
                mac="00-11-32-aa-bb-cc",
                name="Synology NAS",
            )
            self.assertEqual(dev.mac, "00:11:32:AA:BB:CC")
            self.assertEqual(dev.name, "Synology NAS")
            self.assertTrue(dev.saved)

            # 2. First scan finds the NAS and a new router
            events1 = db.apply_scan_results(
                [
                    {
                        "mac": "00:11:32:AA:BB:CC",
                        "ip": "192.168.1.50",
                        "hostname": "diskstation",
                        "open_ports": [80, 5000, 5001],
                    },
                    {
                        "mac": "3C:A6:2F:11:22:33",
                        "ip": "192.168.1.1",
                        "hostname": "fritz.box",
                        "open_ports": [80, 443],
                    },
                ]
            )
            types1 = {e.change_type for e in events1}
            self.assertIn("STATUS_CHANGED", types1)
            self.assertIn("NEW_DEVICE", types1)

            # 3. Second scan: NAS changes IP and opens port 22; Router goes offline
            events2 = db.apply_scan_results(
                [
                    {
                        "mac": "00:11:32:AA:BB:CC",
                        "ip": "192.168.1.55",
                        "hostname": "diskstation",
                        "open_ports": [22, 80, 5000, 5001],
                    }
                ]
            )
            types2 = [e.change_type for e in events2]
            self.assertIn("IP_CHANGED", types2)
            self.assertIn("PORTS_CHANGED", types2)
            self.assertIn("STATUS_CHANGED", types2)  # Router went offline

            # 4. Reload from disk and verify persistence
            db2 = DeviceDatabase(db_file)
            nas = db2.devices["00:11:32:AA:BB:CC"]
            self.assertEqual(nas.ip, "192.168.1.55")
            self.assertEqual(nas.open_ports, [22, 80, 5000, 5001])
            self.assertTrue(nas.has_unacknowledged_change)
            self.assertFalse(db2.devices["3C:A6:2F:11:22:33"].online)

    def test_wol_magic_packet(self) -> None:
        pkt = build_wol_magic_packet("00-11-32-aa-bb-cc")
        self.assertEqual(len(pkt), 102)
        self.assertTrue(pkt.startswith(b"\xff" * 6))
        self.assertEqual(pkt[6:], bytes.fromhex("001132AABBCC") * 16)

    def test_settings_saved_on_close_and_restored_on_open(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "test_settings.json"
            db1 = DeviceDatabase(db_file)
            db1.upsert_manual_device(mac="00:11:32:AA:BB:CC", name="NAS", ip="192.168.178.50")

            root1 = tk.Tk()
            root1.withdraw()
            app1 = DeviceMonitorApp(root1, db1)
            app1.subnet_var.set("192.168.178.0/24")
            app1.auto_scan_var.set(True)
            app1.interval_var.set("10 min")
            app1.toast_var.set(False)
            app1.filter_saved_var.set(True)
            app1.filter_online_var.set(True)
            app1.search_var.set("NAS")
            app1._sort_col = "name"
            app1._sort_desc = True
            app1._selected_mac = "00:11:32:AA:BB:CC"
            app1.db.settings.ports = [80, 443, 5000]
            app1._on_close()

            # Re-open program from the saved database file
            db2 = DeviceDatabase(db_file)
            root2 = tk.Tk()
            root2.withdraw()
            app2 = DeviceMonitorApp(root2, db2)
            self.assertEqual(app2.subnet_var.get(), "192.168.178.0/24")
            self.assertTrue(app2.auto_scan_var.get())
            self.assertEqual(app2.interval_var.get(), "10 min")
            self.assertFalse(app2.toast_var.get())
            self.assertTrue(app2.filter_saved_var.get())
            self.assertTrue(app2.filter_online_var.get())
            self.assertEqual(app2.search_var.get(), "NAS")
            self.assertEqual(app2._sort_col, "name")
            self.assertTrue(app2._sort_desc)
            self.assertEqual(app2._selected_mac, "00:11:32:AA:BB:CC")
            self.assertEqual(app2.db.settings.ports, [80, 443, 5000])
            root2.destroy()

    def test_export_and_import_basic_devices_csv_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db1 = DeviceDatabase(tmp_path / "db1.json")
            db1.upsert_manual_device(
                mac="00:11:32:AA:BB:CC",
                name="Synology NAS",
                ip="192.168.178.50",
                notes="Main Storage",
                saved=True,
            )
            db1.upsert_manual_device(
                mac="3C:A6:2F:11:22:33",
                name="FritzBox Router",
                ip="192.168.178.1",
                notes="Gateway",
                saved=True,
            )

            csv_file = tmp_path / "export.csv"
            json_file = tmp_path / "export.json"
            self.assertEqual(db1.export_basic_devices(csv_file), 2)
            self.assertEqual(db1.export_basic_devices(json_file), 2)

            # Import from CSV into fresh DB
            db_csv = DeviceDatabase(tmp_path / "db_csv.json")
            added, updated = db_csv.import_basic_devices(csv_file)
            self.assertEqual((added, updated), (2, 0))
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].name, "Synology NAS")
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].notes, "Main Storage")

            # Import from JSON into existing DB (should update 2)
            added2, updated2 = db_csv.import_basic_devices(json_file)
            self.assertEqual((added2, updated2), (0, 2))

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


if __name__ == "__main__":
    unittest.main()


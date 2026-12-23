"""Unit tests for the Network Device Monitor."""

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

    def test_win11_ui_layout_status_bar_and_inline_validation(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp, STATUS_BAR_HEIGHT

        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "ui_audit.json"
            db = DeviceDatabase(db_file)
            db.settings.language = "English"
            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)

            # 1. Status bar height (24-28px) and build info copy-to-clipboard
            self.assertGreaterEqual(STATUS_BAR_HEIGHT, 24)
            self.assertLessEqual(STATUS_BAR_HEIGHT, 28)
            self.assertEqual(
                app.build_info_label.cget("text"), app.build_info.status_bar_text
            )
            app._copy_build_info()
            clip = root.clipboard_get()
            self.assertIn(app.build_info.python_version, clip)
            self.assertIn(app.build_info.build_number, clip)

            # 2. Collapsible left navigation rail & view switching (with active accent indicator)
            self.assertFalse(app._nav_collapsed)
            self.assertEqual(
                app._nav_indicators["devices"].cget("bg"), app._nav_palette["accent"]
            )
            self.assertEqual(
                app._nav_buttons["devices"].cget("bg"), app._nav_palette["active_bg"]
            )
            app._toggle_navigation()
            self.assertTrue(app._nav_collapsed)
            app._switch_view("settings")
            self.assertEqual(app._active_view, "settings")
            self.assertEqual(
                app._nav_indicators["settings"].cget("bg"), app._nav_palette["accent"]
            )
            self.assertEqual(
                app._nav_indicators["devices"].cget("bg"), app._nav_palette["rail_bg"]
            )
            app._switch_view("about")
            self.assertEqual(app._active_view, "about")
            self.assertEqual(
                app._nav_indicators["about"].cget("bg"), app._nav_palette["accent"]
            )

            # 3. Inline validation for form fields, subnet, and ports (no modal popups)
            app._prepare_new_device_form()
            app.edit_name_var.set("")
            app.edit_mac_var.set("invalid-mac")
            app.edit_ip_var.set("999.999.1.1")
            app._save_device_from_form()
            self.assertTrue(app.name_error_var.get())
            self.assertTrue(app.mac_error_var.get())
            self.assertTrue(app.ip_error_var.get())

            app.subnet_var.set("not-a-subnet")
            app.start_network_scan()
            self.assertTrue(app.subnet_error_var.get())
            self.assertFalse(app._is_scanning)

            app.ports_var.set("80, 99999, abc")
            app._apply_ports_from_settings()
            self.assertTrue(app.ports_error_var.get())

            # 4. Column visibility toggling & persistence
            app._column_vars["vendor"].set(False)
            app._toggle_column_visibility("vendor")
            app._column_vars["web"].set(False)
            app._toggle_column_visibility("web")
            displayed = tuple(app.tree.cget("displaycolumns"))
            self.assertNotIn("vendor", displayed)
            self.assertNotIn("web", displayed)
            self.assertIn("name", displayed)

            # Attempting to hide the last remaining column must be prevented
            for col in list(app._column_vars.keys()):
                if col != "name":
                    app._column_vars[col].set(False)
            app._column_vars["name"].set(False)
            app._toggle_column_visibility("name")
            self.assertTrue(app._column_vars["name"].get())

            # Restore all, then hide just 'vendor' and 'ports' to test persistence
            app._show_all_columns()
            self.assertEqual(len(app.tree.cget("displaycolumns")), len(app._column_vars))
            app._column_vars["vendor"].set(False)
            app._toggle_column_visibility("vendor")
            app._column_vars["ports"].set(False)
            app._toggle_column_visibility("ports")

            # 5. History table filtering, sorting, and column hiding
            from device_monitor.models import ChangeEvent

            db.history.extend(
                [
                    ChangeEvent(
                        timestamp="2026-11-28 10:00:00",
                        mac="AA:BB:CC:DD:EE:01",
                        device_name="Alpha NAS",
                        change_type="IP_CHANGED",
                        old_value="192.168.1.10",
                        new_value="192.168.1.20",
                        description="Alpha NAS IP changed",
                    ),
                    ChangeEvent(
                        timestamp="2026-11-28 11:00:00",
                        mac="AA:BB:CC:DD:EE:02",
                        device_name="Beta Router",
                        change_type="PORTS_CHANGED",
                        old_value="80",
                        new_value="80, 443",
                        description="Beta Router ports changed",
                    ),
                ]
            )
            app._refresh_history_table()
            self.assertEqual(len(app.hist_tree.get_children()), 2)

            # Filter by type
            app.hist_type_var.set("IP_CHANGED")
            app._on_history_filter_changed()
            self.assertEqual(len(app.hist_tree.get_children()), 1)

            # Filter by search query
            app.hist_type_var.set("ALL")
            app.hist_search_var.set("beta")
            app._on_history_filter_changed()
            self.assertEqual(len(app.hist_tree.get_children()), 1)

            # Sort by device ascending / descending
            app.hist_search_var.set("")
            app._on_history_filter_changed()
            app._sort_history_by_column("device")
            rows_asc = [
                app.hist_tree.item(iid, "values")[2]
                for iid in app.hist_tree.get_children()
            ]
            self.assertEqual(rows_asc, ["Alpha NAS", "Beta Router"])
            app._sort_history_by_column("device")
            rows_desc = [
                app.hist_tree.item(iid, "values")[2]
                for iid in app.hist_tree.get_children()
            ]
            self.assertEqual(rows_desc, ["Beta Router", "Alpha NAS"])

            # Hide history columns & prevent hiding last column
            app._hist_column_vars["old"].set(False)
            app._toggle_history_column_visibility("old")
            self.assertNotIn("old", tuple(app.hist_tree.cget("displaycolumns")))
            for col in list(app._hist_column_vars.keys()):
                if col != "time":
                    app._hist_column_vars[col].set(False)
            app._hist_column_vars["time"].set(False)
            app._toggle_history_column_visibility("time")
            self.assertTrue(app._hist_column_vars["time"].get())

            app._show_all_history_columns()
            app._hist_column_vars["old"].set(False)
            app._toggle_history_column_visibility("old")

            # 6. Copy options on Devices and History tables
            db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:01",
                name="Alpha NAS",
                ip="192.168.1.20",
            )
            app._refresh_device_table()
            app.tree.selection_set("AA:BB:CC:DD:EE:01")
            app._copy_selected_device_row()
            dev_clip = root.clipboard_get()
            self.assertIn("Alpha NAS", dev_clip)
            self.assertIn("192.168.1.20", dev_clip)
            # Hidden columns ('vendor', 'ports') should not be in copied visible row
            self.assertNotIn("Unknown", dev_clip)

            hist_items = app.hist_tree.get_children()
            app.hist_tree.selection_set(hist_items[0])
            app._copy_selected_history_row()
            hist_clip = root.clipboard_get()
            self.assertIn("Beta Router", hist_clip)
            # Hidden history column ('old') should not be in copied visible row
            self.assertNotIn("\t80\t", hist_clip)

            # Copy all visible history rows (includes header + 2 rows)
            app._copy_all_visible_rows(app.hist_tree, "history")
            all_hist_clip = root.clipboard_get()
            self.assertEqual(len(all_hist_clip.splitlines()), 3)
            self.assertIn("Timestamp", all_hist_clip.splitlines()[0])

            # 7. Persistence of nav_collapsed, device & history settings on close
            app._on_close()
            db_reloaded = DeviceDatabase(db_file)
            self.assertTrue(db_reloaded.settings.nav_collapsed)
            self.assertEqual(db_reloaded.settings.hidden_columns, ["vendor", "ports"])
            self.assertEqual(db_reloaded.settings.history_hidden_columns, ["old"])
            self.assertEqual(db_reloaded.settings.history_sort_col, "device")
            self.assertTrue(db_reloaded.settings.history_sort_desc)

    def test_win11_config_persistence_and_corrupt_file_recovery(self) -> None:
        import tkinter as tk
        from device_monitor.build_info import APP_DIR, DEFAULT_LOG_PATH, get_app_data_dir
        from device_monitor.database import (
            DEFAULT_DB_PATH,
            get_db_path_for_environment,
            load_active_environment,
        )
        from device_monitor.gui import DeviceMonitorApp

        # 1. Default config & log paths live in %LocalAppData%\DeviceMonitor, not program dir
        app_data_dir = get_app_data_dir()
        self.assertEqual(DEFAULT_DB_PATH.parent, app_data_dir)
        self.assertEqual(DEFAULT_LOG_PATH.parent, app_data_dir)
        self.assertNotEqual(DEFAULT_DB_PATH.parent.resolve(), APP_DIR.resolve())
        self.assertNotEqual(DEFAULT_LOG_PATH.parent.resolve(), APP_DIR.resolve())

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # 2. Corrupt JSON file falls back cleanly to defaults and creates .corrupt backup
            corrupt_db_path = tmp_path / "corrupt.json"
            corrupt_db_path.write_text("{not valid json!!!", encoding="utf-8")
            db_corrupt = DeviceDatabase(corrupt_db_path)
            self.assertEqual(db_corrupt.devices, {})
            self.assertEqual(db_corrupt.settings.environment, "Home")
            self.assertTrue(corrupt_db_path.with_suffix(".json.corrupt").exists())

            # 3. Functional Home / Lab / Office environment switching isolates DBs & subnets
            home_db_path = get_db_path_for_environment("Home", base_dir=tmp_path)
            db_home = DeviceDatabase(home_db_path)
            db_home.upsert_manual_device(
                mac="00:11:32:AA:BB:CC", name="Home NAS", ip="192.168.178.50"
            )
            db_home.settings.subnet = "192.168.178.0/24"
            db_home.save()

            root1 = tk.Tk()
            root1.withdraw()
            app1 = DeviceMonitorApp(root1, db_home)

            # Verify Home config path & device loaded
            self.assertIn(str(home_db_path), app1.system_info_text.get("1.0", tk.END))
            self.assertEqual(app1.env_badge_label.cget("text"), "[Home]")
            self.assertEqual(len(app1.tree.get_children()), 1)

            # Switch to Lab -> separate empty DB, different subnet & device
            app1.env_var.set("Lab")
            app1._on_environment_changed()
            self.assertEqual(app1.env_badge_label.cget("text"), "[Lab]")
            self.assertIn("Environment:  Lab", app1.system_info_text.get("1.0", tk.END))
            self.assertIn("devices_lab.json", app1.system_info_text.get("1.0", tk.END))
            self.assertEqual(len(app1.tree.get_children()), 0)
            app1.subnet_var.set("10.0.10.0/24")
            app1.db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:01", name="Lab Proxmox", ip="10.0.10.5"
            )
            app1.db.settings.last_export_dir = str(tmp_path)
            app1.db.settings.last_import_dir = str(tmp_path)
            app1._on_close()

            # Verify active environment saved in profile.json and Lab DB isolated from Home DB
            self.assertEqual(load_active_environment(base_dir=tmp_path), "Lab")
            lab_db_reloaded = DeviceDatabase(
                get_db_path_for_environment("Lab", base_dir=tmp_path)
            )
            home_db_reloaded = DeviceDatabase(
                get_db_path_for_environment("Home", base_dir=tmp_path)
            )
            self.assertEqual(lab_db_reloaded.settings.environment, "Lab")
            self.assertEqual(lab_db_reloaded.settings.subnet, "10.0.10.0/24")
            self.assertEqual(lab_db_reloaded.settings.last_export_dir, str(tmp_path))
            self.assertEqual(lab_db_reloaded.settings.last_import_dir, str(tmp_path))
            self.assertIn("AA:BB:CC:DD:EE:01", lab_db_reloaded.devices)
            self.assertNotIn("00:11:32:AA:BB:CC", lab_db_reloaded.devices)
            self.assertIn("00:11:32:AA:BB:CC", home_db_reloaded.devices)
            self.assertNotIn("AA:BB:CC:DD:EE:01", home_db_reloaded.devices)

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

    def test_dark_and_light_theme_switching_and_persistence(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DARK_PALETTE, LIGHT_PALETTE, DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "theme_test.json"
            db1 = DeviceDatabase(db_path)
            root1 = tk.Tk()
            root1.withdraw()
            app1 = DeviceMonitorApp(root1, db1)

            # Switch to Dark Mode live
            app1.theme_var.set("Dark")
            app1._on_theme_changed()
            self.assertTrue(app1._is_dark_mode)
            self.assertEqual(app1._palette, DARK_PALETTE)
            self.assertEqual(app1.root.cget("bg"), DARK_PALETTE["bg"])
            self.assertEqual(
                app1.system_info_text.cget("bg"), DARK_PALETTE["surface"]
            )
            self.assertEqual(
                app1._nav_indicators[app1._active_view].cget("bg"),
                DARK_PALETTE["accent"],
            )

            # Verify clickable KPI tiles toggle filters and update styles
            self.assertFalse(app1.filter_online_var.get())
            app1._on_kpi_tile_click("online")
            self.assertTrue(app1.filter_online_var.get())
            self.assertEqual(
                app1._kpi_tiles["online"]["outer"].cget("highlightbackground"),
                DARK_PALETTE["accent"],
            )
            app1._on_kpi_tile_click("online")
            self.assertFalse(app1.filter_online_var.get())

            # Switch to Light Mode live
            app1.theme_var.set("Light")
            app1._on_theme_changed()
            self.assertFalse(app1._is_dark_mode)
            self.assertEqual(app1._palette, LIGHT_PALETTE)

            # Switch back to Dark and persist across restart
            app1.theme_var.set("Dark")
            app1._on_theme_changed()
            app1._on_close()

            db2 = DeviceDatabase(db_path)
            self.assertEqual(db2.settings.theme_mode, "Dark")
            root2 = tk.Tk()
            root2.withdraw()
            app2 = DeviceMonitorApp(root2, db2)
            self.assertTrue(app2._is_dark_mode)
            self.assertEqual(app2.theme_var.get(), "Dark")
            root2.destroy()

    def test_device_location_and_mobile_flag(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db = DeviceDatabase(tmp_path / "loc_test.json")
            db.settings.language = "English"

            # Save fixed device with location and mobile device with flag
            db.upsert_manual_device(
                mac="00:11:32:AA:BB:CC",
                name="Synology NAS",
                ip="192.168.178.50",
                location="Server Rack",
                is_mobile=False,
            )
            db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:11",
                name="Alex Phone",
                ip="192.168.178.88",
                location="",
                is_mobile=True,
            )

            # Verify CSV & JSON export/import round-trip preserves location & is_mobile
            csv_file = tmp_path / "export_loc.csv"
            json_file = tmp_path / "export_loc.json"
            db.export_basic_devices(csv_file)
            db.export_basic_devices(json_file)

            db_csv = DeviceDatabase(tmp_path / "from_csv.json")
            db_csv.import_basic_devices(csv_file)
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].location, "Server Rack")
            self.assertFalse(db_csv.devices["00:11:32:AA:BB:CC"].is_mobile)
            self.assertTrue(db_csv.devices["AA:BB:CC:DD:EE:11"].is_mobile)

            # Verify GUI display, form population, and search filtering
            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)

            nas_vals = app.tree.item("00:11:32:AA:BB:CC", "values")
            phone_vals = app.tree.item("AA:BB:CC:DD:EE:11", "values")
            self.assertEqual(nas_vals[3], "Server Rack")
            self.assertEqual(phone_vals[3], "Mobile")

            app.search_var.set("mobile")
            self.assertEqual(list(app.tree.get_children()), ["AA:BB:CC:DD:EE:11"])

            app.search_var.set("rack")
            self.assertEqual(list(app.tree.get_children()), ["00:11:32:AA:BB:CC"])

            # Verify Personal / Mobile checkbox disables the Location entry
            app._populate_form(db.devices["AA:BB:CC:DD:EE:11"])
            self.assertEqual(str(app.location_entry.cget("state")), "disabled")
            app._populate_form(db.devices["00:11:32:AA:BB:CC"])
            self.assertEqual(str(app.location_entry.cget("state")), "normal")
            root.destroy()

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

    def test_temporary_environment_cleanup_and_offline_last_seen(self) -> None:
        import tkinter as tk
        from device_monitor.database import get_db_path_for_environment
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            home_path = get_db_path_for_environment("Home", base_dir=tmp_path)
            lab_path = get_db_path_for_environment("Lab", base_dir=tmp_path)

            db_home = DeviceDatabase(home_path)
            db_home.settings.language = "English"
            db_home.upsert_manual_device(
                mac="00:11:32:AA:BB:CC", name="Home NAS", ip="192.168.178.50"
            )
            db_home.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:02", name="Never Seen Dev", ip="192.168.178.99"
            )
            db_home.devices["00:11:32:AA:BB:CC"].last_seen = "2026-12-18 14:30:00"
            db_home.devices["00:11:32:AA:BB:CC"].online = False
            db_home.devices["AA:BB:CC:DD:EE:02"].last_seen = ""
            db_home.devices["AA:BB:CC:DD:EE:02"].online = False
            db_home.save()

            db_lab = DeviceDatabase(lab_path)
            db_lab.upsert_manual_device(
                mac="11:22:33:44:55:66", name="Lab Server", ip="10.0.10.10"
            )

            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db_home)

            # Issue #4: Offline device with last_seen shows timestamp; never-seen shows empty state
            app._render_web_buttons(db_home.devices["00:11:32:AA:BB:CC"])
            texts_seen = [
                w.cget("text")
                for child in app.web_buttons_container.winfo_children()
                for w in child.winfo_children()
                if "text" in w.keys()
            ]
            self.assertTrue(
                any("Last seen online: 2026-12-18 14:30:00" in t for t in texts_seen)
            )

            app._render_web_buttons(db_home.devices["AA:BB:CC:DD:EE:02"])
            texts_never = [
                w.cget("text")
                for child in app.web_buttons_container.winfo_children()
                for w in child.winfo_children()
                if "text" in w.keys()
            ]
            self.assertTrue(
                any("Never seen online" in t for t in texts_never)
            )

            # Issue #1: Switch to Temporary environment -> starts empty, distinct style, never persists
            app._switch_environment("Temporary")
            self.assertTrue(app.db.temporary)
            self.assertEqual(app.env_badge_label.cget("text"), "[Temporary]")
            self.assertEqual(app.env_badge_label.cget("style"), "Warning.TLabel")
            self.assertEqual(len(app.db.devices), 0)

            app.db.upsert_manual_device(
                mac="DE:AD:BE:EF:00:01", name="Guest Router", ip="192.168.50.1"
            )
            self.assertEqual(len(app.db.devices), 1)
            temp_file = get_db_path_for_environment("Temporary", base_dir=tmp_path)
            self.assertFalse(temp_file.exists())

            # Reopening Temporary DB starts empty, and Home DB is completely untouched
            reopened_temp = DeviceDatabase(temp_file, temporary=True)
            self.assertEqual(len(reopened_temp.devices), 0)
            self.assertEqual(len(DeviceDatabase(home_path).devices), 2)

            # Issue #3: Switch back to Home and run Cleanup Environment -> clears Home only, Lab untouched
            app._switch_environment("Home")
            self.assertEqual(len(app.db.devices), 2)
            removed = app._cleanup_current_environment(confirm=False)
            self.assertEqual(removed, 2)
            self.assertEqual(len(app.db.devices), 0)
            self.assertEqual(len(DeviceDatabase(home_path).devices), 0)
            self.assertEqual(len(DeviceDatabase(lab_path).devices), 1)

            app._on_close()

    def test_smart_subnet_mismatch_guardrail_and_startup_hint(self) -> None:
        import tkinter as tk
        from device_monitor.database import (
            find_environment_for_subnet,
            get_db_path_for_environment,
        )
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            home_path = get_db_path_for_environment("Home", base_dir=tmp_path)
            office_path = get_db_path_for_environment("Office", base_dir=tmp_path)

            db_home = DeviceDatabase(home_path)
            db_home.settings.language = "English"
            db_home.settings.subnet = "192.168.178.0/24"
            db_home.upsert_manual_device(
                mac="00:11:32:AA:BB:CC", name="Home NAS", ip="192.168.178.50"
            )

            db_office = DeviceDatabase(office_path)
            db_office.settings.subnet = "10.20.0.0/24"
            db_office.save()

            # Lookup detects Office owns 10.20.0.0/24
            self.assertEqual(
                find_environment_for_subnet(
                    "10.20.0.0/24", base_dir=tmp_path, exclude_env="Home"
                ),
                "Office",
            )
            self.assertIsNone(
                find_environment_for_subnet(
                    "172.16.99.0/24", base_dir=tmp_path, exclude_env="Home"
                )
            )

            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db_home)

            # Same subnet -> no mismatch
            mismatch_same, _ = app._detect_subnet_mismatch(
                ipaddress.IPv4Network("192.168.178.0/24")
            )
            self.assertFalse(mismatch_same)

            # Different subnet on populated Home -> mismatch detected
            mismatch_diff, summary = app._detect_subnet_mismatch(
                ipaddress.IPv4Network("10.20.0.0/24")
            )
            self.assertTrue(mismatch_diff)
            self.assertIn("192.168.178.0/24", summary)

            # Auto-scan silently skips on mismatch without starting a scan
            app.subnet_var.set("10.20.0.0/24")
            app.start_network_scan(is_auto=True)
            self.assertFalse(app._is_scanning)
            self.assertIn("Auto-scan skipped", app.status_var.get())

            # Startup detection shows non-intrusive hint when connected to Office subnet
            app._on_local_network_detected("10.20.0.5", "10.20.0.0/24", ["10.20.0.0/24"])
            self.assertIn("Office", app.status_var.get())

            # Temporary mode never triggers mismatch
            app._switch_environment("Temporary")
            mismatch_temp, _ = app._detect_subnet_mismatch(
                ipaddress.IPv4Network("10.20.0.0/24")
            )
            self.assertFalse(mismatch_temp)
            app._on_close()

    def test_german_and_english_i18n_live_switching_and_persistence(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp
        from device_monitor.i18n import TRANSLATIONS, tr

        # 1. Verify full EN/DE key parity
        self.assertEqual(set(TRANSLATIONS["en"].keys()), set(TRANSLATIONS["de"].keys()))
        self.assertEqual(tr("nav.devices", "en"), "Devices")
        self.assertEqual(tr("nav.devices", "de"), "Geräte")

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "i18n_test.json"
            db = DeviceDatabase(db_path)
            db.settings.language = "English"
            db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:01",
                name="Phone",
                ip="192.168.178.20",
                is_mobile=True,
            )
            db.devices["AA:BB:CC:DD:EE:01"].online = False
            db.devices["AA:BB:CC:DD:EE:01"].last_seen = "2026-12-18 20:00:00"
            db.save()

            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)
            self.assertEqual(app._lang, "en")
            self.assertIn("Devices", app._nav_buttons["devices"].cget("text"))
            self.assertEqual(app.tree.item("AA:BB:CC:DD:EE:01", "values")[3], "Mobile")

            # Live switch to German
            app.lang_var.set("Deutsch")
            app._on_language_changed()
            self.assertEqual(app._lang, "de")
            self.assertIn("Geräte", app._nav_buttons["devices"].cget("text"))
            self.assertIn("Einstellungen", app._nav_buttons["settings"].cget("text"))
            self.assertEqual(app.tree.heading("name", "text"), "Gerätename")
            self.assertEqual(app.tree.heading("location", "text"), "Standort")
            self.assertEqual(app.tree.item("AA:BB:CC:DD:EE:01", "values")[3], "Mobil")

            app._render_web_buttons(db.devices["AA:BB:CC:DD:EE:01"], force=True)
            offline_texts = [
                w.cget("text")
                for child in app.web_buttons_container.winfo_children()
                for w in child.winfo_children()
                if "text" in w.keys()
            ]
            self.assertTrue(
                any("Zuletzt online gesehen: 2026-12-18 20:00:00" in t for t in offline_texts)
            )

            # Verify localized DHCP Server states in German
            dev = db.devices["AA:BB:CC:DD:EE:01"]
            dev.is_dhcp_server = False
            app._populate_form(dev)
            self.assertEqual(app.edit_dhcp_var.get(), "Nein")

            dev.is_dhcp_server = True
            dev.online = True
            app._populate_form(dev)
            self.assertEqual(app.edit_dhcp_var.get(), "Aktiver DHCP-Server")

            dev.online = False
            app._populate_form(dev)
            self.assertEqual(app.edit_dhcp_var.get(), "Letzter DHCP-Server (Offline)")

            # Verify localized Web & Port Access fallback text for online device without web URLs
            dev.online = True
            dev.open_ports = []
            app._render_web_buttons(dev)
            online_texts = [
                w.cget("text")
                for w in app.web_buttons_container.winfo_children()
                if "text" in w.keys()
            ]
            self.assertTrue(
                any("Keine offenen Ports beim letzten Scan gefunden." in t for t in online_texts)
            )

            # Verify localized "Latest Change / Seen" column summaries in German
            dev.last_change_summary = "Came Online | Ports: +opened [80], -closed [22]"
            app._refresh_device_table()
            self.assertEqual(
                app.tree.item("AA:BB:CC:DD:EE:01", "values")[9],
                "Wieder online | Ports: +geöffnet [80], -geschlossen [22]",
            )
            dev.last_change_summary = "Went Offline (last IP: 192.168.178.20)"
            app._refresh_device_table()
            self.assertEqual(
                app.tree.item("AA:BB:CC:DD:EE:01", "values")[9],
                "Offline gegangen (letzte IP: 192.168.178.20)",
            )

            # Verify localized scan progress status bar messages in German
            app._update_scan_progress("Scanning ports on 192.168.178.1 (3/12)...", 0.7)
            self.assertEqual(
                app.status_var.get(),
                "Scanne Ports auf 192.168.178.1 (3/12)...",
            )
            app._update_scan_progress("Reading Windows ARP table & detecting DHCP servers...", 0.52)
            self.assertEqual(
                app.status_var.get(),
                "Lese Windows-ARP-Tabelle & erkenne DHCP-Server...",
            )
            app._on_close()

            # Verify persistence across restart
            db2 = DeviceDatabase(db_path)
            self.assertEqual(db2.settings.language, "Deutsch")

    def test_cross_environment_mac_recognition_on_discovery(self) -> None:
        from device_monitor.database import get_db_path_for_environment
        from device_monitor.i18n import localize_change_summary

        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            # Save a roaming device and an unsaved discovered device in Home
            home_db = DeviceDatabase(get_db_path_for_environment("Home", base_dir=base_dir))
            home_db.settings.environment = "Home"
            home_db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:10",
                name="Work Laptop",
                ip="192.168.178.50",
                notes="ThinkPad X1",
                location="Desk",
                is_mobile=True,
                saved=True,
            )
            home_db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:11",
                name="Unsaved Guest",
                ip="192.168.178.99",
                saved=False,
            )
            home_db.save()

            # Scan the same MACs in Office
            office_db = DeviceDatabase(get_db_path_for_environment("Office", base_dir=base_dir))
            office_db.settings.environment = "Office"
            office_db.apply_scan_results(
                [
                    {
                        "mac": "AA:BB:CC:DD:EE:10",
                        "ip": "10.0.0.42",
                        "hostname": "laptop.office",
                        "open_ports": [445],
                    },
                    {
                        "mac": "AA:BB:CC:DD:EE:11",
                        "ip": "10.0.0.43",
                        "hostname": "",
                        "open_ports": [],
                    },
                ]
            )
            laptop = office_db.devices["AA:BB:CC:DD:EE:10"]
            self.assertEqual(laptop.name, "Work Laptop")
            self.assertEqual(laptop.notes, "ThinkPad X1")
            self.assertTrue(laptop.is_mobile)
            self.assertEqual(laptop.location, "")
            self.assertFalse(laptop.saved)
            self.assertEqual(laptop.ip, "10.0.0.42")
            self.assertEqual(laptop.last_change_summary, "Known from [Home] at 10.0.0.42")
            self.assertEqual(
                localize_change_summary(laptop.last_change_summary, "de"),
                "Bekannt aus [Home] unter 10.0.0.42",
            )

            # Unsaved device from Home should NOT be carried over
            guest = office_db.devices["AA:BB:CC:DD:EE:11"]
            self.assertEqual(guest.name, "")
            self.assertEqual(guest.last_change_summary, "New device discovered at 10.0.0.43")

            # Also recognized in Temporary mode without modifying Home
            temp_db = DeviceDatabase(
                get_db_path_for_environment("Temporary", base_dir=base_dir),
                temporary=True,
            )
            temp_db.apply_scan_results(
                [
                    {
                        "mac": "AA:BB:CC:DD:EE:10",
                        "ip": "172.16.0.15",
                        "hostname": "",
                        "open_ports": [],
                    }
                ]
            )
            temp_laptop = temp_db.devices["AA:BB:CC:DD:EE:10"]
            self.assertEqual(temp_laptop.name, "Work Laptop")
            self.assertTrue(temp_laptop.is_mobile)
            self.assertEqual(temp_laptop.last_change_summary, "Known from [Home] at 172.16.0.15")

            # Verify cross-environment sightings lookup (first_seen / last_seen per environment)
            from device_monitor.database import get_device_environment_sightings

            home_db.devices["AA:BB:CC:DD:EE:10"].first_seen = "2026-12-10 08:00:00"
            home_db.devices["AA:BB:CC:DD:EE:10"].last_seen = "2026-12-22 19:30:00"
            home_db.save()

            office_db.devices["AA:BB:CC:DD:EE:10"].first_seen = "2026-12-19 09:15:00"
            office_db.devices["AA:BB:CC:DD:EE:10"].last_seen = "2026-12-22 14:45:00"
            office_db.save()

            sightings = get_device_environment_sightings(
                "AA:BB:CC:DD:EE:10",
                base_dir=base_dir,
                active_env="Office",
                active_device=office_db.devices["AA:BB:CC:DD:EE:10"],
            )
            by_env = {s["environment"]: s for s in sightings}
            self.assertEqual(set(by_env.keys()), {"Home", "Office"})
            self.assertEqual(by_env["Home"]["first_seen"], "2026-12-10 08:00:00")
            self.assertEqual(by_env["Home"]["last_seen"], "2026-12-22 19:30:00")
            self.assertEqual(by_env["Office"]["first_seen"], "2026-12-19 09:15:00")
            self.assertEqual(by_env["Office"]["last_seen"], "2026-12-22 14:45:00")

            # Verify GUI displays formatted multi-environment sightings in Device Details
            import tkinter as tk
            from device_monitor.gui import DeviceMonitorApp

            root = tk.Tk()
            root.withdraw()
            office_db.settings.language = "English"
            app = DeviceMonitorApp(root, office_db)
            app._populate_form(office_db.devices["AA:BB:CC:DD:EE:10"])
            seen_in_text = app.edit_seen_in_var.get()
            self.assertIn("Home: 2026-12-10 08:00 → 2026-12-22 19:30", seen_in_text)
            self.assertIn("Office: 2026-12-19 09:15 → 2026-12-22 14:45", seen_in_text)
            app._on_close()

    def test_custom_environments_add_rename_delete_and_persistence(self) -> None:
        from device_monitor.database import (
            add_environment_profile,
            delete_environment_profile,
            find_environment_for_subnet,
            get_db_path_for_environment,
            get_device_environment_sightings,
            list_environment_names,
            load_active_environment,
            rename_environment_profile,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = Path(tmpdir)
            # 1. Default seeding
            self.assertEqual(
                list_environment_names(base_dir, include_temporary=True),
                ["Home", "Lab", "Office", "Temporary"],
            )

            # Save a device in Home before renaming
            home_path = get_db_path_for_environment("Home", base_dir=base_dir)
            home_db = DeviceDatabase(home_path)
            home_db.settings.subnet = "192.168.178.0/24"
            home_db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:55",
                name="NAS",
                ip="192.168.178.10",
                saved=True,
            )
            home_db.save()

            # 2. Rename Home -> Zuhause (keeps devices.json intact, no data loss)
            renamed = rename_environment_profile("Home", "Zuhause", base_dir=base_dir)
            self.assertEqual(renamed["name"], "Zuhause")
            self.assertEqual(renamed["file"], "devices.json")
            self.assertEqual(get_db_path_for_environment("Zuhause", base_dir=base_dir), home_path)
            self.assertEqual(load_active_environment(base_dir=base_dir), "Zuhause")
            self.assertEqual(
                find_environment_for_subnet("192.168.178.0/24", base_dir=base_dir),
                "Zuhause",
            )

            # 3. Add custom environment "Elternhaus"
            created = add_environment_profile("Elternhaus", base_dir=base_dir)
            self.assertEqual(created["file"], "devices_elternhaus.json")
            self.assertIn("Elternhaus", list_environment_names(base_dir, include_temporary=False))

            eltern_db = DeviceDatabase(get_db_path_for_environment("Elternhaus", base_dir=base_dir))
            eltern_db.settings.environment = "Elternhaus"
            eltern_db.apply_scan_results(
                [{"mac": "AA:BB:CC:DD:EE:55", "ip": "192.168.2.50", "hostname": "", "open_ports": []}]
            )
            self.assertEqual(eltern_db.devices["AA:BB:CC:DD:EE:55"].name, "NAS")
            self.assertEqual(
                eltern_db.devices["AA:BB:CC:DD:EE:55"].last_change_summary,
                "Known from [Zuhause] at 192.168.2.50",
            )
            sightings = get_device_environment_sightings(
                "AA:BB:CC:DD:EE:55",
                base_dir=base_dir,
                active_env="Elternhaus",
                active_device=eltern_db.devices["AA:BB:CC:DD:EE:55"],
            )
            self.assertEqual({s["environment"] for s in sightings}, {"Zuhause", "Elternhaus"})

            # 4. Reserved/duplicate validation
            with self.assertRaises(ValueError):
                add_environment_profile("Temporary", base_dir=base_dir)
            with self.assertRaises(ValueError):
                add_environment_profile("zuhause", base_dir=base_dir)
            with self.assertRaises(ValueError):
                rename_environment_profile("Temporary", "Other", base_dir=base_dir)

            # 5. Delete custom environment removes DB file and returns fallback
            eltern_file = get_db_path_for_environment("Elternhaus", base_dir=base_dir)
            self.assertTrue(eltern_file.is_file())
            fallback = delete_environment_profile("Elternhaus", base_dir=base_dir)
            self.assertEqual(fallback, "Zuhause")
            self.assertFalse(eltern_file.is_file())
            self.assertNotIn("Elternhaus", list_environment_names(base_dir, include_temporary=True))

            # Cannot delete the last remaining regular environment
            delete_environment_profile("Lab", base_dir=base_dir)
            delete_environment_profile("Office", base_dir=base_dir)
            with self.assertRaises(ValueError):
                delete_environment_profile("Zuhause", base_dir=base_dir)

    def test_randomized_mac_localization_wol_notice_and_prune_offline_unsaved(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp
        from device_monitor.i18n import localize_manufacturer
        from device_monitor.vendors import is_randomized_mac

        # LAA bit (0x02) detection
        self.assertTrue(is_randomized_mac("02:11:22:33:44:55"))
        self.assertTrue(is_randomized_mac("DA:11:22:33:44:55"))
        self.assertFalse(is_randomized_mac("00:11:32:AA:BB:CC"))

        # German localization of manufacturer fallbacks
        self.assertEqual(localize_manufacturer("Private / Randomized MAC", "de"), "Private / Zufällige MAC")
        self.assertEqual(localize_manufacturer("Unknown", "de"), "Unbekannt")
        self.assertEqual(localize_manufacturer("Private / Randomized MAC", "en"), "Private / Randomized MAC")

        with tempfile.TemporaryDirectory() as tmpdir:
            db = DeviceDatabase(Path(tmpdir) / "prune_test.json")
            db.settings.language = "Deutsch"
            # 1. Offline unsaved randomized MAC (should be pruned)
            db.upsert_manual_device(mac="02:AA:BB:CC:DD:01", name="", ip="192.168.1.90", saved=False)
            db.devices["02:AA:BB:CC:DD:01"].online = False
            # 2. Online unsaved randomized MAC (should stay)
            db.upsert_manual_device(mac="02:AA:BB:CC:DD:02", name="", ip="192.168.1.91", saved=False)
            db.devices["02:AA:BB:CC:DD:02"].online = True
            # 3. Offline saved hardware MAC (should stay)
            db.upsert_manual_device(mac="00:11:32:AA:BB:03", name="NAS", ip="192.168.1.10", saved=True)
            db.devices["00:11:32:AA:BB:03"].online = False
            db.save()

            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)

            # Manufacturer localized in table & details
            self.assertEqual(
                app.tree.item("02:AA:BB:CC:DD:01", "values")[5],
                "Private / Zufällige MAC",
            )
            # Offline randomized MAC shows WoL unavailable notice instead of WoL button
            app._render_web_buttons(db.devices["02:AA:BB:CC:DD:01"], force=True)
            rand_texts = [
                w.cget("text")
                for child in app.web_buttons_container.winfo_children()
                for w in child.winfo_children()
                if "text" in w.keys()
            ]
            self.assertTrue(any("Wake-on-LAN ist für private / zufällige MAC-Adressen" in t for t in rand_texts))
            self.assertFalse(any("Wake-on-LAN senden" in t for t in rand_texts))

            # Prune offline unsaved removes only 02:AA:BB:CC:DD:01
            removed = app._prune_offline_unsaved_devices(confirm=False)
            self.assertEqual(removed, 1)
            self.assertNotIn("02:AA:BB:CC:DD:01", db.devices)
            self.assertIn("02:AA:BB:CC:DD:02", db.devices)
            self.assertIn("00:11:32:AA:BB:03", db.devices)
            app._on_close()

    def test_keyboard_shortcuts(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db = DeviceDatabase(Path(tmpdir) / "shortcuts_test.json")
            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)

            # Ctrl+1..4 view switching
            app._shortcut_switch_view("history")
            self.assertEqual(app._active_view, "history")
            app._shortcut_switch_view("settings")
            self.assertEqual(app._active_view, "settings")
            app._shortcut_switch_view("about")
            self.assertEqual(app._active_view, "about")

            # Ctrl+F from About switches to Devices and focuses filter
            app._shortcut_focus_filter()
            self.assertEqual(app._active_view, "devices")

            # Esc clears active filter on Devices
            app.search_var.set("router")
            app._shortcut_escape()
            self.assertEqual(app.search_var.get(), "")

            # Esc clears active filter on History
            app._shortcut_switch_view("history")
            app.hist_search_var.set("IP_CHANGED")
            app._shortcut_escape()
            self.assertEqual(app.hist_search_var.get(), "")

            # Ctrl+N switches to Devices and prepares new device form
            app._shortcut_new_device()
            self.assertEqual(app._active_view, "devices")
            self.assertIsNone(app._selected_mac)
            app._on_close()


if __name__ == "__main__":
    unittest.main()


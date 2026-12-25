"""Unit tests for the Windows 11 Tkinter/ttk GUI, themes, i18n, and shortcuts."""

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


class TestGui(unittest.TestCase):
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
            app1.extended_discovery_var.set(False)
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
            self.assertFalse(app2.extended_discovery_var.get())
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

    def test_ping_latency_display_and_quick_ping_callback(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db = DeviceDatabase(Path(tmpdir) / "ping_test.json")
            db.settings.language = "English"
            db.apply_scan_results(
                [
                    {
                        "mac": "AA:BB:CC:DD:EE:77",
                        "ip": "192.168.178.10",
                        "hostname": "nas",
                        "open_ports": [80],
                        "latency_ms": 0.5,
                    }
                ]
            )
            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)
            dev = db.devices["AA:BB:CC:DD:EE:77"]
            app._populate_form(dev)
            self.assertEqual(app.edit_latency_var.get(), "<1 ms")
            self.assertEqual(app.edit_latency_label.cget("style"), "CardSuccess.TLabel")
            # Optional Ping column is hidden by default and holds formatted latency
            self.assertNotIn("ping", app.tree["displaycolumns"])
            self.assertEqual(app.tree.item("AA:BB:CC:DD:EE:77", "values")[10], "<1 ms")
            app._column_vars["ping"].set(True)
            app._toggle_column_visibility("ping")
            self.assertIn("ping", app.tree["displaycolumns"])

            # High latency -> Warning style & table row updates live
            app._on_quick_ping_done("AA:BB:CC:DD:EE:77", "192.168.178.10", True, 85.0)
            self.assertEqual(app.edit_latency_var.get(), "85 ms")
            self.assertEqual(app.tree.item("AA:BB:CC:DD:EE:77", "values")[10], "85 ms")
            self.assertEqual(app.edit_latency_label.cget("style"), "CardWarning.TLabel")
            self.assertIn("85 ms", app.status_var.get())

            # Timeout -> Muted '—'
            app._on_quick_ping_done("AA:BB:CC:DD:EE:77", "192.168.178.10", False, None)
            self.assertEqual(app.edit_latency_var.get(), "—")
            self.assertEqual(app.edit_latency_label.cget("style"), "CardMuted.TLabel")
            app._on_close()

    def test_column_drag_and_drop_reorder_and_persistence(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "col_order.json"
            db1 = DeviceDatabase(db_path)
            root1 = tk.Tk()
            root1.withdraw()
            app1 = DeviceMonitorApp(root1, db1)

            # Move 'ip' before 'status'
            app1._move_device_column("ip", "status")
            self.assertEqual(app1.tree["displaycolumns"][0], "ip")
            self.assertEqual(app1.tree["displaycolumns"][1], "status")

            # Suppress-next-sort flag prevents accidental sort toggle right after drop
            prev_sort = (app1._sort_col, app1._sort_desc)
            app1._suppress_next_sort = True
            app1._sort_by_column("ip")
            self.assertEqual((app1._sort_col, app1._sort_desc), prev_sort)
            self.assertFalse(app1._suppress_next_sort)

            app1._on_close()

            # Reopen and verify custom column order persisted
            db2 = DeviceDatabase(db_path)
            root2 = tk.Tk()
            root2.withdraw()
            app2 = DeviceMonitorApp(root2, db2)
            self.assertEqual(app2.tree["displaycolumns"][0], "ip")
            self.assertEqual(app2.tree["displaycolumns"][1], "status")

            # Reset Column Order restores default order
            app2._reset_column_order()
            self.assertEqual(app2.tree["displaycolumns"][0], "status")
            app2._on_close()

    def test_responsive_layout_and_collapsible_inspector(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "responsive.json"
            db1 = DeviceDatabase(db_path)
            db1.settings.language = "English"
            root1 = tk.Tk()
            root1.withdraw()
            app1 = DeviceMonitorApp(root1, db1)

            # 1. Minimum window size supports Windows 11 half-screen Snap
            min_w, min_h = root1.minsize()
            self.assertEqual((min_w, min_h), (820, 600))

            # 2. Collapsible inspector toggles cleanly and auto-opens on New Device
            self.assertTrue(app1._inspector_visible)
            self.assertEqual(app1.inspector_pane.winfo_manager(), "grid")
            self.assertEqual(int(app1.inspector_pane.grid_info()["column"]), 1)
            app1._shortcut_toggle_inspector()
            self.assertFalse(app1._inspector_visible)
            self.assertEqual(app1.inspector_pane.winfo_manager(), "")

            app1._prepare_new_device_form()
            self.assertTrue(app1._inspector_visible)
            self.assertEqual(app1.inspector_pane.winfo_manager(), "grid")

            # 3. Responsive breakpoints (nav auto-collapse + vertical stacking + compact chrome)
            scale = app1._dpi_scale()
            self.assertFalse(app1._nav_collapsed)
            app1._apply_responsive_layout(int(round(820 * scale)))
            self.assertTrue(app1._nav_collapsed)
            self.assertTrue(app1._nav_auto_collapsed)
            self.assertFalse(app1._nav_user_collapsed)
            self.assertTrue(app1._compact_layout)
            self.assertFalse(app1._ultra_compact_layout)
            # At 820px, header/KPI/filter stay single-row to preserve vertical height
            self.assertEqual(int(app1._devices_actions.grid_info()["row"]), 0)
            self.assertEqual(int(app1._filter_secondary.grid_info()["row"]), 0)
            self.assertEqual(int(app1._clear_alerts_btn.grid_info()["row"]), 0)
            # Inspector stacks below table at full width on narrow windows
            self.assertEqual(int(app1.inspector_pane.grid_info()["row"]), 1)
            self.assertEqual(int(app1.inspector_pane.grid_info()["column"]), 0)
            # Settings & About wide control rows also wrap cleanly onto row 1
            self.assertEqual(int(app1._settings_env_controls.grid_info()["row"]), 1)
            self.assertEqual(int(app1._settings_ports_controls.grid_info()["row"]), 1)
            self.assertEqual(int(app1._about_legal_btns.grid_info()["row"]), 1)

            app1._apply_responsive_layout(int(round(720 * scale)))
            self.assertTrue(app1._ultra_compact_layout)
            self.assertEqual(int(app1._devices_actions.grid_info()["row"]), 1)
            self.assertEqual(int(app1._filter_secondary.grid_info()["row"]), 1)
            self.assertEqual(int(app1._clear_alerts_btn.grid_info()["row"]), 1)

            app1._apply_responsive_layout(int(round(1300 * scale)))
            self.assertFalse(app1._nav_collapsed)
            self.assertFalse(app1._compact_layout)
            self.assertFalse(app1._ultra_compact_layout)
            self.assertEqual(int(app1._devices_actions.grid_info()["row"]), 0)
            self.assertEqual(int(app1._filter_secondary.grid_info()["row"]), 0)
            self.assertEqual(int(app1._clear_alerts_btn.grid_info()["row"]), 0)
            # Back to side-by-side on wide windows
            self.assertEqual(int(app1.inspector_pane.grid_info()["row"]), 0)
            self.assertEqual(int(app1.inspector_pane.grid_info()["column"]), 1)

            # Hide inspector and persist on close
            app1._toggle_inspector()
            self.assertFalse(app1._inspector_visible)
            app1._on_close()

            # 4. Persisted inspector_visible=False restores on reopen
            db2 = DeviceDatabase(db_path)
            root2 = tk.Tk()
            root2.withdraw()
            app2 = DeviceMonitorApp(root2, db2)
            self.assertFalse(app2._inspector_visible)
            self.assertEqual(app2.inspector_pane.winfo_manager(), "")
            app2._on_close()

    def test_ux_polish_empty_states_dirty_save_filter_clear_and_copy_feedback(self) -> None:
        import tkinter as tk
        from device_monitor.gui import DeviceMonitorApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "ux_polish.json"
            db = DeviceDatabase(db_path)
            db.settings.language = "English"
            root = tk.Tk()
            root.withdraw()
            app = DeviceMonitorApp(root, db)

            # 1. Empty state shown initially when no devices exist
            self.assertEqual(app._devices_empty_frame.winfo_manager(), "place")
            self.assertIn("No devices", app._devices_empty_title_var.get())
            self.assertEqual(app._history_empty_frame.winfo_manager(), "place")

            # Add a device -> empty state disappears
            dev = db.upsert_manual_device(mac="AA:BB:CC:11:22:33", name="Router", ip="192.168.1.1")
            app._refresh_device_table()
            self.assertEqual(app._devices_empty_frame.winfo_manager(), "")
            self.assertEqual(app.devices_filtered_var.get(), "")

            # 2. Filter to 0 matches -> filtered empty state, clear button visible, filtered count shown
            app.search_var.set("nonexistent-device")
            self.assertEqual(app.clear_search_btn.winfo_manager(), "pack")
            self.assertEqual(app.devices_filtered_var.get(), "0 of 1")
            self.assertEqual(app._devices_empty_frame.winfo_manager(), "place")
            self.assertIn("No matching", app._devices_empty_title_var.get())

            app._clear_all_device_filters()
            self.assertEqual(app.search_var.get(), "")
            self.assertEqual(app.clear_search_btn.winfo_manager(), "")
            self.assertEqual(app._devices_empty_frame.winfo_manager(), "")

            # 3. Unsaved-changes indicator on Save button
            app._populate_form(dev)
            self.assertFalse(app._inspector_dirty)
            self.assertEqual(app.save_device_btn.cget("text"), "Save")
            app.edit_notes_var.set("Living room rack")
            self.assertTrue(app._inspector_dirty)
            self.assertEqual(app.save_device_btn.cget("text"), "Save •")
            self.assertEqual(app.save_device_btn.cget("style"), "Primary.TButton")

            app._save_device_from_form()
            self.assertFalse(app._inspector_dirty)
            self.assertEqual(app.save_device_btn.cget("text"), "Save")

            # 4. Inline checkmark feedback on Copy button
            app._copy_to_clipboard("192.168.1.1", app.copy_ip_btn, "Copy")
            self.assertEqual(app.copy_ip_btn.cget("text"), "✓")

            # 5. Switching Wi-Fi / adapters refreshes subnet selector and Local IP
            app._on_local_network_detected(
                "192.168.178.10", "192.168.178.0/24", ["192.168.178.0/24"]
            )
            self.assertEqual(app.subnet_var.get(), "192.168.178.0/24")
            app._on_local_network_detected(
                "10.20.30.5", "10.20.30.0/24", ["10.20.30.0/24"], silent_if_unchanged=True
            )
            self.assertEqual(app.local_ip, "10.20.30.5")
            self.assertEqual(app.subnet_var.get(), "10.20.30.0/24")
            self.assertIn("10.20.30.0/24", tuple(app.subnet_entry.cget("values")))
            self.assertIn("10.20.30.5", app.status_var.get())
            app._on_close()


if __name__ == "__main__":
    unittest.main()

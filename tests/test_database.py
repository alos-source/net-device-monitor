"""Unit tests for DeviceDatabase persistence, import/export, and environments."""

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


class TestDatabase(unittest.TestCase):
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


    def test_export_and_import_basic_devices_csv_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db1 = DeviceDatabase(tmp_path / "db1.json")
            db1.upsert_manual_device(
                mac="00:11:32:AA:BB:CC",
                name="Synology NAS",
                ip="192.168.178.50",
                location="Server Rack",
                is_mobile=False,
                notes="Main Storage",
                saved=True,
            )
            db1.upsert_manual_device(
                mac="3C:A6:2F:11:22:33",
                name="Work Phone",
                ip="192.168.178.60",
                location="",
                is_mobile=True,
                notes="iPhone",
                saved=True,
            )

            csv_file = tmp_path / "export.csv"
            json_file = tmp_path / "export.json"
            self.assertEqual(db1.export_basic_devices(csv_file), 2)
            self.assertEqual(db1.export_basic_devices(json_file), 2)

            # Import from CSV into fresh DB (preserves location and is_mobile)
            db_csv = DeviceDatabase(tmp_path / "db_csv.json")
            added, updated = db_csv.import_basic_devices(csv_file)
            self.assertEqual((added, updated), (2, 0))
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].name, "Synology NAS")
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].location, "Server Rack")
            self.assertFalse(db_csv.devices["00:11:32:AA:BB:CC"].is_mobile)
            self.assertEqual(db_csv.devices["00:11:32:AA:BB:CC"].notes, "Main Storage")
            self.assertTrue(db_csv.devices["3C:A6:2F:11:22:33"].is_mobile)
            self.assertEqual(db_csv.devices["3C:A6:2F:11:22:33"].location, "")

            # Import from JSON into existing DB (should update 2)
            added2, updated2 = db_csv.import_basic_devices(json_file)
            self.assertEqual((added2, updated2), (0, 2))

            # Import German semicolon-separated Excel CSV with localized headers
            de_csv = tmp_path / "de_import.csv"
            de_csv.write_text(
                "MAC-Adresse;Gerätename;IP-Adresse;Standort;Mobil;Notizen;Gespeichert\n"
                "AA:BB:CC:DD:EE:99;Drucker;192.168.178.80;Büro;Nein;LaserJet;Ja\n",
                encoding="utf-8-sig",
            )
            added3, updated3 = db_csv.import_basic_devices(de_csv)
            self.assertEqual((added3, updated3), (1, 0))
            printer = db_csv.devices["AA:BB:CC:DD:EE:99"]
            self.assertEqual(printer.name, "Drucker")
            self.assertEqual(printer.location, "Büro")
            self.assertFalse(printer.is_mobile)
            self.assertEqual(printer.notes, "LaserJet")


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
            # (0xAA has the IEEE LAA bit set -> auto-flagged as Personal / Mobile on discovery)
            guest = office_db.devices["AA:BB:CC:DD:EE:11"]
            self.assertEqual(guest.name, "")
            self.assertTrue(guest.is_mobile)
            self.assertEqual(guest.last_change_summary, "New device discovered at 10.0.0.43")

            # Hardware OUI MAC stays non-mobile by default, and manual override on randomized MAC persists
            office_db.upsert_manual_device(
                mac="AA:BB:CC:DD:EE:11",
                name="Fixed LXC",
                ip="10.0.0.43",
                location="Rack",
                is_mobile=False,
            )
            office_db.apply_scan_results(
                [
                    {"mac": "AA:BB:CC:DD:EE:11", "ip": "10.0.0.43", "hostname": "", "open_ports": []},
                    {"mac": "00:11:32:99:88:77", "ip": "10.0.0.44", "hostname": "", "open_ports": []},
                ]
            )
            self.assertFalse(office_db.devices["AA:BB:CC:DD:EE:11"].is_mobile)
            self.assertFalse(office_db.devices["00:11:32:99:88:77"].is_mobile)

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



if __name__ == "__main__":
    unittest.main()

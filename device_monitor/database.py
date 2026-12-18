"""Persistent storage and change-detection logic for the device database."""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import logging
from pathlib import Path
import shutil
import threading
from typing import Any, Iterable

from .build_info import (
    APP_DIR,
    ENVIRONMENTS,
    get_app_data_dir,
    is_temporary_environment,
    normalize_environment,
)
from .models import AppSettings, ChangeEvent, Device, is_valid_mac, normalize_mac, now_iso

LEGACY_DB_PATH = APP_DIR / "devices.json"
DEFAULT_DB_PATH = get_app_data_dir() / "devices.json"
PROFILE_FILENAME = "profile.json"
MAX_HISTORY_ENTRIES = 500
_logger = logging.getLogger("device_monitor")


def get_db_path_for_environment(
    environment: str, base_dir: Path | None = None
) -> Path:
    """Return the JSON database file path for a given environment (Home, Lab, Office)."""
    env = normalize_environment(environment)
    directory = Path(base_dir) if base_dir is not None else get_app_data_dir()
    if env == "Home":
        return directory / "devices.json"
    return directory / f"devices_{env.lower()}.json"


def load_active_environment(base_dir: Path | None = None) -> str:
    """Load the last selected environment from profile.json (defaults to 'Home')."""
    directory = Path(base_dir) if base_dir is not None else get_app_data_dir()
    profile_path = directory / PROFILE_FILENAME
    if not profile_path.exists():
        return "Home"
    try:
        raw = json.loads(profile_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return normalize_environment(str(raw.get("active_environment", "Home")))
    except Exception as exc:
        _logger.warning("Corrupt profile file %s (%s); falling back to Home.", profile_path, exc)
    return "Home"


def save_active_environment(environment: str, base_dir: Path | None = None) -> None:
    """Persist the active environment selection to profile.json."""
    env = normalize_environment(environment)
    directory = Path(base_dir) if base_dir is not None else get_app_data_dir()
    profile_path = directory / PROFILE_FILENAME
    try:
        directory.mkdir(parents=True, exist_ok=True)
        tmp_path = profile_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps({"active_environment": env}, indent=2), encoding="utf-8"
        )
        tmp_path.replace(profile_path)
    except OSError as exc:
        _logger.warning("Failed to save active environment to %s: %s", profile_path, exc)


def find_environment_for_subnet(
    target_subnet: str,
    base_dir: Path | None = None,
    exclude_env: str = "",
) -> str | None:
    """Return the regular environment name whose saved subnet matches `target_subnet`, if any."""
    raw = (target_subnet or "").strip()
    if not raw:
        return None
    try:
        target_net = ipaddress.IPv4Network(raw, strict=False)
    except ValueError:
        return None

    excluded = normalize_environment(exclude_env) if exclude_env else ""
    for env in ENVIRONMENTS:
        if is_temporary_environment(env) or env == excluded:
            continue
        db_path = get_db_path_for_environment(env, base_dir=base_dir)
        if not db_path.is_file():
            continue
        try:
            data = json.loads(db_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            settings = data.get("settings", {})
            saved_sub = str(settings.get("subnet", "")).strip() if isinstance(settings, dict) else ""
            if saved_sub and ipaddress.IPv4Network(saved_sub, strict=False) == target_net:
                return env
        except Exception:
            continue
    return None


class DeviceDatabase:
    """Thread-safe JSON-backed database of network devices, settings, and change history.

    When ``temporary=True``, the database operates purely in memory: it always starts
    empty and never reads from or writes to disk.
    """

    def __init__(
        self, db_path: Path | str = DEFAULT_DB_PATH, temporary: bool = False
    ) -> None:
        self.db_path = Path(db_path)
        self.temporary = bool(temporary)
        self._lock = threading.RLock()
        self.settings: AppSettings = AppSettings()
        if self.temporary:
            self.settings.environment = "Temporary"
        self.devices: dict[str, Device] = {}
        self.history: list[ChangeEvent] = []
        self.load()

    def _migrate_legacy_db_if_needed(self) -> None:
        """One-time migration of legacy program-folder devices.json to %LocalAppData%."""
        if (
            self.db_path == DEFAULT_DB_PATH
            and not self.db_path.exists()
            and LEGACY_DB_PATH.exists()
            and LEGACY_DB_PATH.resolve() != self.db_path.resolve()
        ):
            try:
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(LEGACY_DB_PATH, self.db_path)
                _logger.info(
                    "Migrated legacy database from %s to %s",
                    LEGACY_DB_PATH,
                    self.db_path,
                )
            except OSError as exc:
                _logger.warning("Failed to migrate legacy database: %s", exc)

    def load(self) -> None:
        """Load database from disk if it exists, falling back cleanly to defaults on corruption."""
        with self._lock:
            if self.temporary:
                self.devices = {}
                self.history = []
                return
            self._migrate_legacy_db_if_needed()
            if not self.db_path.exists():
                self.save()
                return
            try:
                raw = json.loads(self.db_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("Database root JSON must be an object.")
                self.settings = AppSettings.from_dict(raw.get("settings", {}))
                loaded_devices: dict[str, Device] = {}
                raw_devices = raw.get("devices", {})
                if isinstance(raw_devices, dict):
                    for mac_key, dev_dict in raw_devices.items():
                        if not isinstance(dev_dict, dict):
                            continue
                        try:
                            item = dict(dev_dict)
                            if "mac" not in item:
                                item["mac"] = mac_key
                            dev = Device.from_dict(item)
                            loaded_devices[dev.mac] = dev
                        except Exception as item_exc:
                            _logger.warning("Skipping corrupt device record '%s': %s", mac_key, item_exc)
                self.devices = loaded_devices

                loaded_history: list[ChangeEvent] = []
                raw_history = raw.get("history", [])
                if isinstance(raw_history, list):
                    for item in raw_history[:MAX_HISTORY_ENTRIES]:
                        if not isinstance(item, dict):
                            continue
                        try:
                            loaded_history.append(ChangeEvent.from_dict(item))
                        except Exception as evt_exc:
                            _logger.warning("Skipping corrupt history entry: %s", evt_exc)
                self.history = loaded_history
            except Exception as exc:
                _logger.warning(
                    "Corrupt database file %s (%s); backing up and falling back to defaults.",
                    self.db_path,
                    exc,
                )
                try:
                    backup_path = self.db_path.with_suffix(".json.corrupt")
                    shutil.copy2(self.db_path, backup_path)
                except OSError:
                    pass
                self.settings = AppSettings()
                self.devices = {}
                self.history = []

    def save(self) -> None:
        """Persist current database state atomically to disk (no-op in Temporary mode)."""
        with self._lock:
            if self.temporary:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "settings": self.settings.to_dict(),
                "devices": {
                    mac: dev.to_dict()
                    for mac, dev in sorted(
                        self.devices.items(),
                        key=lambda item: (not item[1].saved, item[1].name.lower(), item[0]),
                    )
                },
                "history": [evt.to_dict() for evt in self.history[:MAX_HISTORY_ENTRIES]],
            }
            tmp_path = self.db_path.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp_path.replace(self.db_path)

    def upsert_manual_device(
        self,
        mac: str,
        name: str,
        ip: str = "",
        notes: str = "",
        saved: bool = True,
        location: str = "",
        is_mobile: bool = False,
    ) -> Device:
        """Create or update a device entry manually (by MAC and Device-Name)."""
        norm_mac = normalize_mac(mac)
        name = name.strip()
        ip = ip.strip()
        notes = notes.strip()
        location = location.strip()
        with self._lock:
            ts = now_iso()
            existing = self.devices.get(norm_mac)
            if existing is None:
                dev = Device(
                    mac=norm_mac,
                    name=name,
                    saved=saved,
                    ip=ip,
                    notes=notes,
                    location=location,
                    is_mobile=bool(is_mobile),
                    first_seen=ts,
                    last_changed=ts,
                )
                self.devices[norm_mac] = dev
                self._record_event(
                    mac=norm_mac,
                    device_name=dev.display_name,
                    change_type="DEVICE_ADDED",
                    old_value="",
                    new_value=f"Name='{name}', IP='{ip or 'N/A'}'",
                    description=f"Added device {dev.display_name} ({norm_mac}) to database",
                )
            else:
                old_name = existing.name
                old_ip = existing.ip
                existing.name = name
                existing.saved = saved
                existing.notes = notes
                existing.location = location
                existing.is_mobile = bool(is_mobile)
                if ip and ip != existing.ip:
                    existing.ip = ip
                    self._record_event(
                        mac=norm_mac,
                        device_name=existing.display_name,
                        change_type="IP_CHANGED",
                        old_value=old_ip or "None",
                        new_value=ip,
                        description=f"{existing.display_name}: IP manually updated ({old_ip or 'None'} -> {ip})",
                    )
                if old_name != name:
                    self._record_event(
                        mac=norm_mac,
                        device_name=existing.display_name,
                        change_type="DEVICE_RENAMED",
                        old_value=old_name or "<Unnamed>",
                        new_value=name or "<Unnamed>",
                        description=f"Device ({norm_mac}) renamed: '{old_name or '<Unnamed>'}' -> '{name or '<Unnamed>'}'",
                    )
                dev = existing
            self.save()
            return dev

    def delete_device(self, mac: str) -> bool:
        """Remove a device from the database."""
        norm_mac = normalize_mac(mac)
        with self._lock:
            dev = self.devices.pop(norm_mac, None)
            if dev is not None:
                self._record_event(
                    mac=norm_mac,
                    device_name=dev.display_name,
                    change_type="DEVICE_REMOVED",
                    old_value=dev.ip or "N/A",
                    new_value="Removed",
                    description=f"Removed {dev.display_name} ({norm_mac}) from database",
                )
                self.save()
                return True
            return False

    def acknowledge_device_change(self, mac: str) -> None:
        """Clear the unacknowledged change highlight on a device."""
        norm_mac = normalize_mac(mac)
        with self._lock:
            dev = self.devices.get(norm_mac)
            if dev is not None:
                dev.has_unacknowledged_change = False
                self.save()

    def acknowledge_all_changes(self) -> None:
        """Clear unacknowledged change flags on all devices."""
        with self._lock:
            for dev in self.devices.values():
                dev.has_unacknowledged_change = False
            self.save()

    def clear_devices(self) -> int:
        """Remove all device entries from the current environment and return the count removed."""
        with self._lock:
            count = len(self.devices)
            if count == 0:
                return 0
            self.devices.clear()
            self._record_event(
                mac="—",
                device_name="Environment Cleanup",
                change_type="DEVICE_REMOVED",
                old_value=f"{count} device(s)",
                new_value="0 devices",
                description=f"Cleared all {count} device(s) from environment '{self.settings.environment}'",
            )
            self.save()
            return count

    def clear_history(self) -> None:
        """Clear the parameter change log."""
        with self._lock:
            self.history.clear()
            self.save()

    def export_basic_devices(
        self, export_path: Path | str, saved_only: bool = False
    ) -> int:
        """
        Export basic device data (mac, name, ip, notes, saved) to a CSV or JSON file.
        Returns the number of exported devices.
        """
        target = Path(export_path)
        with self._lock:
            devices_list = sorted(
                (
                    d
                    for d in self.devices.values()
                    if (not saved_only or d.saved)
                ),
                key=lambda d: (not d.saved, d.name.lower(), d.mac),
            )
            records = [
                {
                    "mac": d.mac,
                    "name": d.name,
                    "ip": d.ip,
                    "location": d.location,
                    "is_mobile": d.is_mobile,
                    "notes": d.notes,
                    "saved": d.saved,
                }
                for d in devices_list
            ]

        if target.suffix.lower() == ".csv":
            with target.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=[
                        "mac",
                        "name",
                        "ip",
                        "location",
                        "is_mobile",
                        "notes",
                        "saved",
                    ],
                )
                writer.writeheader()
                writer.writerows(records)
        else:
            target.write_text(
                json.dumps(records, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        return len(records)

    def import_basic_devices(self, import_path: Path | str) -> tuple[int, int]:
        """
        Import basic device data (mac, name, ip, notes, saved) from a CSV or JSON file.
        Returns (added_count, updated_count).
        """
        source = Path(import_path)
        content = source.read_text(encoding="utf-8-sig").strip()
        if not content:
            return (0, 0)

        raw_entries: list[dict[str, Any]] = []
        if source.suffix.lower() == ".csv" or (
            not content.startswith("[") and not content.startswith("{")
        ):
            first_line = content.splitlines()[0]
            delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
            reader = csv.reader(io.StringIO(content), delimiter=delimiter)
            rows = [row for row in reader if any(cell.strip() for cell in row)]
            if not rows:
                return (0, 0)

            first_row_lower = [c.strip().lower() for c in rows[0]]
            if "mac" in first_row_lower or not is_valid_mac(rows[0][0]):
                headers = first_row_lower
                for row in rows[1:]:
                    entry: dict[str, Any] = {}
                    for idx, col_name in enumerate(headers):
                        if idx < len(row):
                            entry[col_name] = row[idx].strip()
                    raw_entries.append(entry)
            else:
                # Headerless CSV: mac, name[, ip, notes, saved]
                for row in rows:
                    entry = {
                        "mac": row[0].strip() if len(row) > 0 else "",
                        "name": row[1].strip() if len(row) > 1 else "",
                        "ip": row[2].strip() if len(row) > 2 else "",
                        "notes": row[3].strip() if len(row) > 3 else "",
                        "saved": row[4].strip() if len(row) > 4 else "true",
                    }
                    raw_entries.append(entry)
        else:
            parsed = json.loads(content)
            if isinstance(parsed, list):
                raw_entries = [item for item in parsed if isinstance(item, dict)]
            elif isinstance(parsed, dict):
                devs_section = parsed.get("devices", parsed)
                if isinstance(devs_section, list):
                    raw_entries = [item for item in devs_section if isinstance(item, dict)]
                elif isinstance(devs_section, dict):
                    for k, v in devs_section.items():
                        if isinstance(v, dict):
                            item_copy = dict(v)
                            item_copy.setdefault("mac", k)
                            raw_entries.append(item_copy)

        added = 0
        updated = 0
        with self._lock:
            ts = now_iso()
            for item in raw_entries:
                raw_mac = str(
                    item.get("mac") or item.get("mac_address") or ""
                ).strip()
                if not is_valid_mac(raw_mac):
                    continue
                norm_mac = normalize_mac(raw_mac)
                name = str(
                    item.get("name")
                    or item.get("device_name")
                    or item.get("devicename")
                    or ""
                ).strip()
                ip = str(item.get("ip") or item.get("ip_address") or "").strip()
                location = str(item.get("location") or "").strip()
                raw_mobile = item.get("is_mobile", item.get("mobile", False))
                if isinstance(raw_mobile, str):
                    is_mobile = raw_mobile.strip().lower() in {"true", "1", "yes", "ja"}
                else:
                    is_mobile = bool(raw_mobile)
                notes = str(item.get("notes") or item.get("note") or "").strip()
                raw_saved = item.get("saved", True)
                if isinstance(raw_saved, str):
                    saved = raw_saved.strip().lower() not in {"false", "0", "no", "nein"}
                else:
                    saved = bool(raw_saved)

                existing = self.devices.get(norm_mac)
                if existing is None:
                    self.devices[norm_mac] = Device(
                        mac=norm_mac,
                        name=name,
                        saved=saved,
                        ip=ip,
                        location=location,
                        is_mobile=is_mobile,
                        notes=notes,
                        first_seen=ts,
                        last_changed=ts,
                    )
                    added += 1
                else:
                    if name:
                        existing.name = name
                    if ip:
                        existing.ip = ip
                    if location:
                        existing.location = location
                    if "is_mobile" in item or "mobile" in item:
                        existing.is_mobile = is_mobile
                    if notes:
                        existing.notes = notes
                    existing.saved = saved
                    updated += 1

            if added or updated:
                self._record_event(
                    mac="—",
                    device_name="Database Import",
                    change_type="DEVICE_ADDED",
                    old_value="",
                    new_value=f"+{added} added, {updated} updated",
                    description=f"Imported devices from {source.name}: {added} added, {updated} updated",
                )
                self.save()

        return (added, updated)

    def apply_scan_results(
        self,
        discovered: Iterable[dict],
    ) -> list[ChangeEvent]:
        """
        Compare scan results with the current device database, update device states,
        and return all newly detected parameter ChangeEvents.

        Each item in `discovered` has keys:
          - mac: str
          - ip: str
          - hostname: str
          - open_ports: list[int]
        """
        with self._lock:
            ts = now_iso()
            new_events: list[ChangeEvent] = []
            seen_macs: set[str] = set()

            for item in discovered:
                mac = normalize_mac(item["mac"])
                ip = str(item.get("ip", "")).strip()
                hostname = str(item.get("hostname", "")).strip()
                open_ports = sorted({int(p) for p in item.get("open_ports", [])})
                seen_macs.add(mac)

                existing = self.devices.get(mac)
                has_dhcp_key = "is_dhcp_server" in item
                is_dhcp_server = (
                    bool(item["is_dhcp_server"])
                    if has_dhcp_key
                    else (existing.is_dhcp_server if existing is not None else False)
                )

                if existing is None:
                    # Brand-new device discovered on the network
                    dhcp_suffix = " [👑 Active DHCP Server]" if is_dhcp_server else ""
                    dev = Device(
                        mac=mac,
                        name="",
                        saved=False,
                        ip=ip,
                        hostname=hostname,
                        open_ports=open_ports,
                        online=True,
                        is_dhcp_server=is_dhcp_server,
                        first_seen=ts,
                        last_seen=ts,
                        last_changed=ts,
                        has_unacknowledged_change=True,
                        last_change_summary=f"New device discovered at {ip}{dhcp_suffix}",
                    )
                    self.devices[mac] = dev
                    ports_str = ", ".join(map(str, open_ports)) if open_ports else "none"
                    evt = self._record_event(
                        mac=mac,
                        device_name=dev.display_name,
                        change_type="NEW_DEVICE",
                        old_value="Not seen",
                        new_value=f"IP {ip} (Ports: {ports_str}){dhcp_suffix}",
                        description=f"New device {dev.display_name} [{mac}] found at {ip} (Open ports: {ports_str}){dhcp_suffix}",
                    )
                    new_events.append(evt)
                    continue

                # Device already exists in DB — check parameter changes
                device_changes: list[str] = []

                # 1. Online status change (Offline -> Online)
                # Note: If first time seen online after manual creation (last_seen == ""), also record
                was_never_seen = not existing.last_seen
                if not existing.online:
                    existing.online = True
                    if was_never_seen:
                        msg = f"{existing.display_name} [{mac}] is now Online at {ip}"
                        evt = self._record_event(
                            mac=mac,
                            device_name=existing.display_name,
                            change_type="STATUS_CHANGED",
                            old_value="Never Seen",
                            new_value=f"Online ({ip})",
                            description=msg,
                        )
                        device_changes.append(f"Now Online at {ip}")
                        new_events.append(evt)
                    else:
                        msg = f"{existing.display_name} [{mac}] came back Online at {ip}"
                        evt = self._record_event(
                            mac=mac,
                            device_name=existing.display_name,
                            change_type="STATUS_CHANGED",
                            old_value="Offline",
                            new_value="Online",
                            description=msg,
                        )
                        device_changes.append("Came Online")
                        new_events.append(evt)

                # 2. IP address change
                if existing.ip and ip and existing.ip != ip:
                    old_ip = existing.ip
                    existing.ip = ip
                    evt = self._record_event(
                        mac=mac,
                        device_name=existing.display_name,
                        change_type="IP_CHANGED",
                        old_value=old_ip,
                        new_value=ip,
                        description=f"{existing.display_name} [{mac}] IP changed: {old_ip} -> {ip}",
                    )
                    device_changes.append(f"IP: {old_ip} -> {ip}")
                    new_events.append(evt)
                elif not existing.ip and ip:
                    existing.ip = ip

                # 3. Open ports change (only report if device was already seen before or had ports configured)
                if not was_never_seen and existing.open_ports != open_ports:
                    old_set = set(existing.open_ports)
                    new_set = set(open_ports)
                    opened = sorted(new_set - old_set)
                    closed = sorted(old_set - new_set)
                    old_ports_str = ", ".join(map(str, existing.open_ports)) or "none"
                    new_ports_str = ", ".join(map(str, open_ports)) or "none"
                    diff_parts: list[str] = []
                    if opened:
                        diff_parts.append(f"+opened {opened}")
                    if closed:
                        diff_parts.append(f"-closed {closed}")
                    diff_summary = ", ".join(diff_parts)
                    existing.open_ports = open_ports
                    evt = self._record_event(
                        mac=mac,
                        device_name=existing.display_name,
                        change_type="PORTS_CHANGED",
                        old_value=old_ports_str,
                        new_value=new_ports_str,
                        description=f"{existing.display_name} ({existing.ip}) ports changed ({diff_summary})",
                    )
                    device_changes.append(f"Ports: {diff_summary}")
                    new_events.append(evt)
                else:
                    existing.open_ports = open_ports

                # 4. Active DHCP Server role change
                if has_dhcp_key and existing.is_dhcp_server != is_dhcp_server:
                    old_dhcp = "Active DHCP Server" if existing.is_dhcp_server else "No"
                    new_dhcp = "Active DHCP Server" if is_dhcp_server else "No"
                    existing.is_dhcp_server = is_dhcp_server
                    if is_dhcp_server:
                        desc = f"{existing.display_name} ({existing.ip}) detected as Active DHCP Server"
                        device_changes.append("👑 Active DHCP Server")
                    else:
                        desc = f"{existing.display_name} ({existing.ip}) is no longer an active DHCP Server"
                        device_changes.append("DHCP Server inactive")
                    evt = self._record_event(
                        mac=mac,
                        device_name=existing.display_name,
                        change_type="DHCP_CHANGED",
                        old_value=old_dhcp,
                        new_value=new_dhcp,
                        description=desc,
                    )
                    new_events.append(evt)

                # 5. Update hostname if resolved
                if hostname and hostname != existing.hostname:
                    existing.hostname = hostname

                existing.last_seen = ts
                if device_changes:
                    existing.last_changed = ts
                    existing.has_unacknowledged_change = True
                    existing.last_change_summary = " | ".join(device_changes)

            # Check devices that were previously online but not seen in this scan
            for mac, dev in self.devices.items():
                if mac not in seen_macs and dev.online:
                    dev.online = False
                    dev.is_dhcp_server = False
                    dev.last_changed = ts
                    dev.has_unacknowledged_change = True
                    dev.last_change_summary = f"Went Offline (last IP: {dev.ip or 'N/A'})"
                    evt = self._record_event(
                        mac=mac,
                        device_name=dev.display_name,
                        change_type="STATUS_CHANGED",
                        old_value="Online",
                        new_value="Offline",
                        description=f"{dev.display_name} [{mac}] went Offline (was at {dev.ip or 'N/A'})",
                    )
                    new_events.append(evt)

            # Check if multiple ("rogue") active DHCP servers are online simultaneously
            active_dhcp_devs = [
                d for d in self.devices.values() if d.online and d.is_dhcp_server
            ]
            if len(active_dhcp_devs) > 1:
                servers_list_str = ", ".join(
                    f"{d.display_name} ({d.ip})" for d in active_dhcp_devs
                )
                for d in active_dhcp_devs:
                    d.has_unacknowledged_change = True
                    d.last_changed = ts
                    d.last_change_summary = f"⚠ Multiple DHCP Servers active ({len(active_dhcp_devs)})!"
                conflict_evt = self._record_event(
                    mac=", ".join(d.mac for d in active_dhcp_devs),
                    device_name="Multiple DHCP Servers",
                    change_type="DHCP_CONFLICT",
                    old_value="1 DHCP Server",
                    new_value=f"{len(active_dhcp_devs)} Active DHCP Servers",
                    description=f"⚠ Warning: Multiple active DHCP servers detected on the network: {servers_list_str}",
                )
                new_events.append(conflict_evt)

            self.save()
            return new_events

    def apply_single_device_rescan(
        self,
        mac: str,
        ip: str,
        is_online: bool,
        open_ports: list[int],
        is_dhcp_server: bool = False,
    ) -> list[ChangeEvent]:
        """Update only a single rescanned device without touching other devices' timestamps."""
        norm_mac = normalize_mac(mac)
        sorted_ports = sorted({int(p) for p in open_ports})
        with self._lock:
            existing = self.devices.get(norm_mac)
            if existing is None:
                return []

            ts = now_iso()
            new_events: list[ChangeEvent] = []
            device_changes: list[str] = []

            if is_online:
                was_never_seen = not existing.last_seen
                if not existing.online:
                    existing.online = True
                    if was_never_seen:
                        evt = self._record_event(
                            mac=norm_mac,
                            device_name=existing.display_name,
                            change_type="STATUS_CHANGED",
                            old_value="Never Seen",
                            new_value=f"Online ({ip})",
                            description=f"{existing.display_name} [{norm_mac}] is now Online at {ip}",
                        )
                        device_changes.append(f"Now Online at {ip}")
                    else:
                        evt = self._record_event(
                            mac=norm_mac,
                            device_name=existing.display_name,
                            change_type="STATUS_CHANGED",
                            old_value="Offline",
                            new_value="Online",
                            description=f"{existing.display_name} [{norm_mac}] came back Online at {ip}",
                        )
                        device_changes.append("Came Online")
                    new_events.append(evt)

                if not was_never_seen and existing.open_ports != sorted_ports:
                    old_set = set(existing.open_ports)
                    new_set = set(sorted_ports)
                    opened = sorted(new_set - old_set)
                    closed = sorted(old_set - new_set)
                    diff_parts: list[str] = []
                    if opened:
                        diff_parts.append(f"+opened {opened}")
                    if closed:
                        diff_parts.append(f"-closed {closed}")
                    diff_summary = ", ".join(diff_parts)
                    old_ports_str = ", ".join(map(str, existing.open_ports)) or "none"
                    new_ports_str = ", ".join(map(str, sorted_ports)) or "none"
                    existing.open_ports = sorted_ports
                    evt = self._record_event(
                        mac=norm_mac,
                        device_name=existing.display_name,
                        change_type="PORTS_CHANGED",
                        old_value=old_ports_str,
                        new_value=new_ports_str,
                        description=f"{existing.display_name} ({existing.ip}) ports changed ({diff_summary})",
                    )
                    device_changes.append(f"Ports: {diff_summary}")
                    new_events.append(evt)
                else:
                    existing.open_ports = sorted_ports

                if existing.is_dhcp_server != is_dhcp_server:
                    old_dhcp = "Active DHCP Server" if existing.is_dhcp_server else "No"
                    new_dhcp = "Active DHCP Server" if is_dhcp_server else "No"
                    existing.is_dhcp_server = is_dhcp_server
                    desc = (
                        f"{existing.display_name} ({existing.ip}) detected as Active DHCP Server"
                        if is_dhcp_server
                        else f"{existing.display_name} ({existing.ip}) is no longer an active DHCP Server"
                    )
                    device_changes.append(
                        "Active DHCP Server" if is_dhcp_server else "DHCP Server inactive"
                    )
                    evt = self._record_event(
                        mac=norm_mac,
                        device_name=existing.display_name,
                        change_type="DHCP_CHANGED",
                        old_value=old_dhcp,
                        new_value=new_dhcp,
                        description=desc,
                    )
                    new_events.append(evt)

                existing.last_seen = ts
                if device_changes:
                    existing.last_changed = ts
                    existing.has_unacknowledged_change = True
                    existing.last_change_summary = " | ".join(device_changes)
            elif existing.online:
                existing.online = False
                existing.is_dhcp_server = False
                existing.last_changed = ts
                existing.has_unacknowledged_change = True
                existing.last_change_summary = f"Went Offline (last IP: {existing.ip or 'N/A'})"
                evt = self._record_event(
                    mac=norm_mac,
                    device_name=existing.display_name,
                    change_type="STATUS_CHANGED",
                    old_value="Online",
                    new_value="Offline",
                    description=f"{existing.display_name} [{norm_mac}] went Offline (was at {existing.ip or 'N/A'})",
                )
                new_events.append(evt)

            self.save()
            return new_events

    def _record_event(
        self,
        mac: str,
        device_name: str,
        change_type: str,
        old_value: str,
        new_value: str,
        description: str,
    ) -> ChangeEvent:
        evt = ChangeEvent(
            timestamp=now_iso(),
            mac=mac,
            device_name=device_name,
            change_type=change_type,
            old_value=old_value,
            new_value=new_value,
            description=description,
        )
        self.history.insert(0, evt)
        if len(self.history) > MAX_HISTORY_ENTRIES:
            del self.history[MAX_HISTORY_ENTRIES:]
        return evt


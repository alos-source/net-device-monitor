"""Lightweight German/English internationalization (i18n) for Network Device Monitor."""

from __future__ import annotations

import ctypes
import locale
import re
import sys
from typing import Any

LANGUAGE_MODES: tuple[str, ...] = ("System", "English", "Deutsch")


def detect_windows_language() -> str:
    """Return 'de' if Windows/system UI language is German, otherwise 'en'."""
    if sys.platform == "win32":
        try:
            # Primary language ID is in the low 10 bits; LANG_GERMAN == 0x07
            lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            if (lang_id & 0x3FF) == 0x07:
                return "de"
            return "en"
        except Exception:
            pass
    try:
        loc = (locale.getlocale()[0] or "").lower()
        if loc.startswith("de"):
            return "de"
    except Exception:
        pass
    return "en"


def normalize_language_mode(raw: str) -> str:
    """Normalize a stored/user language mode to one of ('System', 'English', 'Deutsch')."""
    low = (raw or "System").strip().lower()
    mapping = {
        "system": "System",
        "auto": "System",
        "english": "English",
        "en": "English",
        "deutsch": "Deutsch",
        "german": "Deutsch",
        "de": "Deutsch",
    }
    return mapping.get(low, "System")


def resolve_language_code(mode: str) -> str:
    """Resolve a language mode ('System', 'English', 'Deutsch') to 'en' or 'de'."""
    norm = normalize_language_mode(mode)
    if norm == "Deutsch":
        return "de"
    if norm == "English":
        return "en"
    return detect_windows_language()


TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Network Device Monitor",
        # Navigation
        "nav.devices": "Devices",
        "nav.history": "History",
        "nav.settings": "Settings",
        "nav.about": "About",
        # Devices view header & toolbar
        "devices.title": "Network Devices",
        "devices.temp_badge": "Temporary Session (cleared on close)",
        "devices.subnet": "Subnet:",
        "devices.new_device": "＋ New Device",
        "devices.scan_network": "Scan Network",
        "devices.scanning": "Scanning...",
        "devices.clear_alerts": "Clear Alerts",
        "devices.filter": "Filter:",
        "devices.filter_saved": "Saved",
        "devices.filter_online": "Online",
        "devices.filter_alerts": "Alerts",
        "devices.columns": "Columns",
        "devices.show_all_columns": "Show All Columns",
        "devices.reset_column_order": "Reset Column Order",
        "devices.copy_row": "Copy Row",
        "devices.details_hide": "Details ▸",
        "devices.details_show": "◂ Details",
        "devices.showing_filtered": "{shown} of {total}",
        # Tooltips
        "tip.nav_toggle": "Expand / collapse navigation sidebar",
        "tip.scan": "Scan active subnet for online devices & ports (F5)",
        "tip.new_device": "Create a new monitored device entry (Ctrl+N)",
        "tip.toggle_details": "Show / hide Device Details panel (Ctrl+D)",
        "tip.filter": "Filter by name, IP, MAC, manufacturer, location, or port (Ctrl+F)",
        "tip.clear_filter": "Clear search text (Esc)",
        # Empty states
        "empty.devices_title": "No devices in [{env}] yet",
        "empty.devices_desc": "Click Scan Network (F5) to discover devices on your local subnet.",
        "empty.filtered_title": "No matching devices",
        "empty.filtered_desc": "No devices match your active filters ({total} device(s) hidden).",
        "empty.clear_filters": "Clear Filters",
        "empty.history_title": "No changes recorded yet",
        "empty.history_desc": "IP, port, online/offline, and DHCP changes will appear here after scanning.",
        "empty.history_filtered_title": "No matching history entries",
        "empty.history_filtered_desc": "Adjust or clear your active history filters ({total} entry/entries hidden).",
        # KPI tiles
        "kpi.online": "Online",
        "kpi.saved": "Saved",
        "kpi.offline": "Offline",
        "kpi.alerts": "Alerts",
        "kpi.dhcp": "DHCP Server",
        "kpi.dhcp_multi": "{count} servers!",
        # Device table columns
        "col.status": "Status",
        "col.saved": "DB",
        "col.name": "Device Name",
        "col.location": "Location",
        "col.mac": "MAC Address",
        "col.vendor": "Manufacturer",
        "col.ip": "IP Address",
        "col.ports": "Open Ports",
        "col.web": "Web-Management",
        "col.change": "Latest Change / Seen",
        "col.ping": "Ping",
        # Device table values
        "val.online": "Online",
        "val.offline": "Offline",
        "val.saved": "Saved",
        "val.discovered": "Discovered",
        "val.mobile": "Mobile",
        "val.mobile_loc": "Mobile ({loc})",
        "val.seen": "Seen: {ts}",
        "val.never_seen": "Never seen",
        # Device inspector
        "inspector.title": "Device Details",
        "inspector.name": "Device Name:",
        "inspector.mac": "MAC Address:",
        "inspector.vendor": "Manufacturer:",
        "inspector.ip": "IP Address:",
        "inspector.hostname": "Hostname:",
        "inspector.dhcp": "DHCP Server:",
        "inspector.ping": "Ping:",
        "inspector.ping_btn": "Ping",
        "inspector.ping_running": "...",
        "inspector.location": "Location:",
        "inspector.notes": "Notes:",
        "inspector.copy": "Copy",
        "inspector.monitor_db": "Monitor in DB",
        "inspector.mobile": "Personal / Mobile",
        "inspector.save": "Save",
        "inspector.save_dirty": "Save •",
        "inspector.copied_btn": "✓",
        "inspector.rescan": "Rescan",
        "inspector.rescanning": "Rescanning...",
        "inspector.clear_alert": "Clear Alert",
        "inspector.delete": "Delete",
        "inspector.dhcp_active": "Active DHCP Server",
        "inspector.dhcp_offline": "Last known DHCP Server (Offline)",
        "inspector.dhcp_no": "No",
        "inspector.seen_in": "Seen in:",
        "inspector.info": "Detected Info:",
        # Web & Port Access card
        "web.title": "Web & Port Access",
        "web.empty": "Select a device in the table to inspect open ports and launch management interfaces.",
        "web.offline_notice": "Offline — port and web links unavailable.",
        "web.last_seen": "Last seen online: {ts}",
        "web.never_seen_online": "Last seen online: Never seen online",
        "web.send_wol": "Send Wake-on-LAN ({mac})",
        "web.wol_random_mac": "Wake-on-LAN is unavailable for private / randomized MAC addresses.",
        "web.last_ports": "Last known open ports: {ports}",
        "web.no_ports": "No open ports detected in last scan.\nTry opening HTTP/HTTPS directly:",
        # History view
        "history.title": "Parameter Change History & Alerts",
        "history.clear": "Clear History",
        "history.ack_all": "Acknowledge All Alerts",
        "history.type": "Type:",
        "history.showing": "Showing {shown} of {filtered} matching ({total} total)",
        "hcol.time": "Timestamp",
        "hcol.type": "Change Type",
        "hcol.device": "Device Name",
        "hcol.mac": "MAC Address",
        "hcol.old": "Previous Value",
        "hcol.new": "New Value",
        "hcol.desc": "Details",
        # Settings view
        "settings.title": "Settings",
        "settings.card_env": "Network Environment — [{env}]",
        "settings.card_env_settings": "Environment Settings [{env}] — Scanning & Data",
        "settings.card_global": "Global App Settings (All Environments)",
        "settings.card_scan": "Network Scanning & Ports",
        "settings.ports_title": "TCP Ports to Scan",
        "settings.ports_desc": "Comma-separated list of ports checked on each active device",
        "settings.apply_ports": "Apply Ports",
        "settings.autoscan_title": "Automatic Background Scan",
        "settings.autoscan_desc": "Periodically scan the active subnet and alert on device changes",
        "settings.autoscan_every": "Every",
        "settings.ext_disc_title": "Extended Device Discovery (mDNS, SSDP, NetBIOS & HTTP Title)",
        "settings.ext_disc_desc": "Resolve local device names, models, and web titles automatically (disable for minimal/quiet scans)",
        "settings.card_appearance": "Appearance & Network Environment",
        "settings.env_title": "Network Environment Profile",
        "settings.env_desc": "Isolated device database, change history, and subnet per network",
        "settings.env_override_note": " (startup default from DEVICE_MONITOR_ENV)",
        "settings.env_add": "＋ New",
        "settings.env_rename": "Rename",
        "settings.env_delete": "Delete",
        "settings.prune_title": "Prune Offline Unsaved Devices",
        "settings.prune_desc": "Remove only offline discovered (unsaved) entries, e.g. rotated random MACs — saved devices stay untouched",
        "settings.prune_btn": "Prune Offline Unsaved...",
        "settings.cleanup_title": "Clear All Devices in Environment",
        "settings.cleanup_desc": "Remove every saved and discovered device from the active environment (other environments stay unchanged)",
        "settings.cleanup_btn": "Clear All Devices...",
        "settings.theme_title": "App Theme",
        "settings.theme_desc": "Follow Windows 11 system theme or force Light / Dark Mode",
        "settings.lang_title": "Language / Sprache",
        "settings.lang_desc": "Follow Windows display language or choose English / Deutsch",
        "settings.card_util": "Notifications & Data Management",
        "settings.toast_title": "Windows 11 Toast Notifications",
        "settings.toast_desc": "Show native alerts when devices go online/offline or change IP/ports",
        "settings.enabled": "Enabled",
        "settings.test_alert": "Test Alert",
        "settings.io_title": "Import / Export Devices",
        "settings.io_desc": "Backup or migrate master device data (MAC, Name, IP, Location, Mobile, Notes) as CSV or JSON",
        "settings.export": "Export...",
        "settings.import": "Import...",
        # About view
        "about.title": "About Network Device Monitor",
        "about.card": "Build & Runtime Traceability",
        "about.copy_info": "Copy System Info",
        "about.open_config": "Open Config Folder",
        "about.open_log": "Open Log Folder",
        "about.view_license": "View License",
        "about.source_repo": "Source Code (GitHub)",
        "about.check_updates": "Check for Updates",
        "about.checking_updates": "Checking...",
        "about.update_title": "Check for Updates",
        "about.update_latest": "You are already running the latest version (v{current}).",
        "about.update_available": "A new version (v{latest}) is available (installed: v{current}).\n\nOpen the GitHub release page now?",
        "about.update_error": "Could not check for updates:\n{err}",
        "about.license_summary": "MIT License · Copyright (c) 2026 alos-source",
        "about.license_title": "MIT License",
        "about.close": "Close",
        "about.temp_config": "(Temporary — in-memory, cleared on close)",
        "about.shortcuts_card": "Keyboard Shortcuts",
        "shortcut.scan": "Scan Network",
        "shortcut.rescan": "Rescan selected device",
        "shortcut.filter": "Focus search / filter box",
        "shortcut.new_device": "New device form",
        "shortcut.save": "Save device details",
        "shortcut.toggle_details": "Toggle Device Details panel",
        "shortcut.escape": "Cancel active scan or clear filter",
        "shortcut.views": "Switch views (Devices, History, Settings, About)",
        # Status bar & common messages
        "status.ready": "Ready",
        "status.ready_ip": "Ready (Local IP: {ip})",
        "status.ready_env_hint": "Ready (Local IP: {ip}) — Detected '{env}' subnet ({subnet}); click [{active}] to switch.",
        "status.cancel": "✕ Cancel",
        "status.copied_build": "Copied build & system info to clipboard.",
        "status.copied_val": "Copied '{val}' to clipboard.",
        "status.theme_set": "Theme set to {mode} ({resolved} Mode).",
        "status.lang_set": "Language set to {mode}.",
        "status.scan_cancelled": "Network scan cancelled.",
        "status.cancelling_scan": "Cancelling network scan...",
        "status.cancelling_rescan": "Cancelling device rescan...",
        "status.scan_done_changes": "Scan complete: {online} online, {changes} change(s) detected.",
        "status.scan_done_none": "Scan complete: {online} active devices (no changes).",
        "status.scan_failed": "Scan failed: {err}",
        "status.rescanning": "Rescanning {name} ({ip})...",
        "status.rescan_done": "Rescanned {ip}: {state} (Ports: {ports})",
        "status.rescan_cancelled": "Rescan cancelled for {ip}.",
        "status.rescan_failed": "Rescan failed for {ip}: {err}",
        "status.ping_ok": "Ping {ip}: {latency}",
        "status.ping_fail": "Ping {ip}: No reply (timeout)",
        "status.ping_terminal": "Opened continuous ping (ping -t) for {ip}.",
        "status.switched_temp": "Switched to [Temporary] session (starts empty; cleared on close).",
        "status.switched_env": "Switched to [{env}] environment ({count} device(s)).",
        "status.saved_device": "Saved device '{name}' [{mac}]",
        "status.deleted_device": "Deleted device {mac}",
        "status.ack_all": "All parameter change alerts acknowledged.",
        "status.cleared_env": "Cleared {count} device(s) from [{env}] environment.",
        "status.pruned_env": "Removed {count} offline unsaved device(s) from [{env}].",
        "status.env_added": "Created and switched to [{env}] environment.",
        "status.env_renamed": "Renamed environment [{old}] to [{new}].",
        "status.env_deleted": "Deleted environment [{env}].",
        "status.autoscan_skipped": "Auto-scan skipped: '{subnet}' does not match [{env}] ({existing}).",
        # Validation & Dialogs
        "err.name_required": "Device Name is required.",
        "err.mac_invalid": "Enter a valid MAC (e.g. AA:BB:CC:DD:EE:FF).",
        "err.ip_invalid": "'{ip}' is not a valid IPv4 address.",
        "err.subnet_invalid": "Invalid IPv4 CIDR (e.g. 192.168.1.0/24).",
        "err.fix_fields": "Please correct the highlighted form fields.",
        "err.ports_invalid": "Invalid port(s): {tokens} (must be 1-65535).",
        "err.ports_empty": "Enter at least one valid TCP port (1-65535).",
        "dlg.delete_title": "Delete Device",
        "dlg.delete_msg": "Remove '{name}' ({mac}) from the database?",
        "dlg.clear_hist_title": "Clear Change History",
        "dlg.clear_hist_msg": "Clear all entries in the Parameter Change History log?",
        "dlg.cleanup_title": "Cleanup Environment",
        "dlg.env_add_title": "New Environment",
        "dlg.env_add_prompt": "Enter a name for the new network environment:",
        "dlg.env_rename_title": "Rename Environment",
        "dlg.env_rename_prompt": "Enter a new name for '{env}':",
        "dlg.env_delete_title": "Delete Environment",
        "dlg.env_delete_confirm": (
            "Delete environment '{env}' and its saved device database?\n\n"
            "This action cannot be undone."
        ),
        "dlg.cleanup_empty": "The '{env}' environment already has no devices.",
        "dlg.cleanup_confirm": (
            "Remove all {count} device(s) from the '{env}' environment?\n\n"
            "Other environments and their device lists will remain unchanged.\n"
            "This action cannot be undone."
        ),
        "dlg.prune_title": "Prune Offline Unsaved Devices",
        "dlg.prune_empty": "There are no offline unsaved devices in '{env}'.",
        "dlg.prune_confirm": (
            "Remove {count} offline unsaved device(s) from '{env}'?\n\n"
            "Saved devices and currently online devices will remain unchanged."
        ),
        "dlg.mismatch_title": "Subnet Mismatch",
        "dlg.mismatch_tip": "\nNote: '{subnet}' matches your saved '{env}' environment.",
        "dlg.mismatch_msg": (
            "The target subnet '{subnet}' does not match existing devices in "
            "'{active}' ({existing}).{tip}\n\n"
            "• Yes = Switch to [Temporary] and scan there (keeps '{active}' clean)\n"
            "• No = Scan into '{active}' anyway\n"
            "• Cancel = Abort scan"
        ),
        "dlg.export_empty_title": "No Devices",
        "dlg.export_empty_msg": "There are currently no devices to export.",
        "dlg.export_scope_title": "Export Scope",
        "dlg.export_scope_msg": (
            "Export ONLY devices marked as Saved in Database?\n\n"
            "• Yes = Export only Saved devices\n"
            "• No = Export all devices (Saved + Discovered)\n"
            "• Cancel = Abort export"
        ),
        "dlg.export_title": "Export Device Data ({env})",
        "dlg.export_ok_title": "Export Successful",
        "dlg.export_ok_msg": "Exported {count} device(s) to:\n{path}",
        "dlg.export_err_title": "Export Error",
        "dlg.export_err_msg": "Failed to export devices:\n{err}",
        "dlg.import_title": "Import Device Data ({env})",
        "dlg.import_ok_title": "Import Complete",
        "dlg.import_ok_msg": (
            "Successfully imported device data:\n\n"
            "• Added: {added} new device(s)\n"
            "• Updated: {updated} existing device(s)"
        ),
        "dlg.import_err_title": "Import Error",
        "dlg.import_err_msg": "Failed to import devices from {path}:\n{err}",
        "status.exported": "Exported {count} device(s) to {path}",
        "status.imported": "Imported devices: {added} added, {updated} updated.",
        "ctx.wol": "⚡  Send Wake-on-LAN ({mac})",
        "ctx.rdp": "🖥  Open RDP Client ({ip}:{port})",
        "ctx.ssh": "💻  Open SSH Terminal ({ip}:{port})",
        "ctx.open_url": "{icon}  Open {url}  (Port {port})",
        "ctx.open_all_web": "🚀  Open All {count} Web Ports in Browser",
        "ctx.open_http": "🌐  Open http://{ip}",
        "ctx.open_https": "🔒  Open https://{ip}",
        "ctx.ping_t": "📶  Continuous Ping (ping -t {ip})",
        "ctx.copy_cell": "📋  Copy {col} ({preview})",
        "ctx.copy_row": "📋  Copy Row (Tab-Separated)",
        "ctx.copy_ip": "📋  Copy IP Address ({ip})",
        "ctx.copy_mac": "📋  Copy MAC Address ({mac})",
        "ctx.copy_all": "📋  Copy All Visible Rows (with Headers)",
    },
    "de": {
        "app.title": "Netzwerk-Gerätemonitor",
        # Navigation
        "nav.devices": "Geräte",
        "nav.history": "Verlauf",
        "nav.settings": "Einstellungen",
        "nav.about": "Info",
        # Devices view header & toolbar
        "devices.title": "Netzwerkgeräte",
        "devices.temp_badge": "Temporäre Sitzung (wird beim Schließen geleert)",
        "devices.subnet": "Subnetz:",
        "devices.new_device": "＋ Neues Gerät",
        "devices.scan_network": "Netzwerk scannen",
        "devices.scanning": "Scanne...",
        "devices.clear_alerts": "Hinweise löschen",
        "devices.filter": "Filter:",
        "devices.filter_saved": "Gespeichert",
        "devices.filter_online": "Online",
        "devices.filter_alerts": "Änderungen",
        "devices.columns": "Spalten",
        "devices.show_all_columns": "Alle Spalten anzeigen",
        "devices.reset_column_order": "Spaltenreihenfolge zurücksetzen",
        "devices.copy_row": "Zeile kopieren",
        "devices.details_hide": "Details ▸",
        "devices.details_show": "◂ Details",
        "devices.showing_filtered": "{shown} von {total}",
        # Tooltips
        "tip.nav_toggle": "Navigationsleiste ein-/ausklappen",
        "tip.scan": "Aktives Subnetz nach Online-Geräten & Ports scannen (F5)",
        "tip.new_device": "Neues überwachtes Gerät anlegen (Strg+N)",
        "tip.toggle_details": "Gerätedetails-Leiste ein-/ausblenden (Strg+D)",
        "tip.filter": "Nach Name, IP, MAC, Hersteller, Standort oder Port filtern (Strg+F)",
        "tip.clear_filter": "Suchtext leeren (Esc)",
        # Empty states
        "empty.devices_title": "Noch keine Geräte in [{env}]",
        "empty.devices_desc": "Klicke auf Netzwerk scannen (F5), um Geräte im lokalen Subnetz zu finden.",
        "empty.filtered_title": "Keine passenden Geräte",
        "empty.filtered_desc": "Keine Geräte entsprechen den aktiven Filtern ({total} ausgeblendet).",
        "empty.clear_filters": "Filter zurücksetzen",
        "empty.history_title": "Noch keine Änderungen protokolliert",
        "empty.history_desc": "IP-, Port-, Online/Offline- und DHCP-Änderungen erscheinen hier nach dem Scannen.",
        "empty.history_filtered_title": "Keine passenden Verlaufseinträge",
        "empty.history_filtered_desc": "Aktive Verlaufsfilter anpassen oder zurücksetzen ({total} ausgeblendet).",
        # KPI tiles
        "kpi.online": "Online",
        "kpi.saved": "Gespeichert",
        "kpi.offline": "Offline",
        "kpi.alerts": "Hinweise",
        "kpi.dhcp": "DHCP-Server",
        "kpi.dhcp_multi": "{count} Server!",
        # Device table columns
        "col.status": "Status",
        "col.saved": "DB",
        "col.name": "Gerätename",
        "col.location": "Standort",
        "col.mac": "MAC-Adresse",
        "col.vendor": "Hersteller",
        "col.ip": "IP-Adresse",
        "col.ports": "Offene Ports",
        "col.web": "Web-Verwaltung",
        "col.change": "Letzte Änderung / Gesehen",
        "col.ping": "Ping",
        # Device table values
        "val.online": "Online",
        "val.offline": "Offline",
        "val.saved": "Gespeichert",
        "val.discovered": "Erkannt",
        "val.mobile": "Mobil",
        "val.mobile_loc": "Mobil ({loc})",
        "val.seen": "Gesehen: {ts}",
        "val.never_seen": "Nie gesehen",
        # Device inspector
        "inspector.title": "Gerätedetails",
        "inspector.name": "Gerätename:",
        "inspector.mac": "MAC-Adresse:",
        "inspector.vendor": "Hersteller:",
        "inspector.ip": "IP-Adresse:",
        "inspector.hostname": "Hostname:",
        "inspector.dhcp": "DHCP-Server:",
        "inspector.ping": "Ping:",
        "inspector.ping_btn": "Ping",
        "inspector.ping_running": "...",
        "inspector.location": "Standort:",
        "inspector.notes": "Notizen:",
        "inspector.copy": "Kopieren",
        "inspector.monitor_db": "In DB überwachen",
        "inspector.mobile": "Persönlich / Mobil",
        "inspector.save": "Speichern",
        "inspector.save_dirty": "Speichern •",
        "inspector.copied_btn": "✓",
        "inspector.rescan": "Neu prüfen",
        "inspector.rescanning": "Prüfe...",
        "inspector.clear_alert": "Hinweis löschen",
        "inspector.delete": "Löschen",
        "inspector.dhcp_active": "Aktiver DHCP-Server",
        "inspector.dhcp_offline": "Letzter DHCP-Server (Offline)",
        "inspector.dhcp_no": "Nein",
        "inspector.seen_in": "Gesehen in:",
        "inspector.info": "Erkannte Info:",
        # Web & Port Access card
        "web.title": "Web- & Portzugriff",
        "web.empty": "Wähle ein Gerät in der Tabelle aus, um offene Ports und Verwaltungsoberflächen anzuzeigen.",
        "web.offline_notice": "Offline — Port- und Web-Links nicht verfügbar.",
        "web.last_seen": "Zuletzt online gesehen: {ts}",
        "web.never_seen_online": "Zuletzt online gesehen: Nie online gesehen",
        "web.send_wol": "Wake-on-LAN senden ({mac})",
        "web.wol_random_mac": "Wake-on-LAN ist für private / zufällige MAC-Adressen nicht verfügbar.",
        "web.last_ports": "Zuletzt offene Ports: {ports}",
        "web.no_ports": "Keine offenen Ports beim letzten Scan gefunden.\nHTTP/HTTPS direkt öffnen:",
        # History view
        "history.title": "Änderungsverlauf & Hinweise",
        "history.clear": "Verlauf leeren",
        "history.ack_all": "Alle Hinweise bestätigen",
        "history.type": "Typ:",
        "history.showing": "{shown} von {filtered} passenden Einträgen ({total} gesamt)",
        "hcol.time": "Zeitstempel",
        "hcol.type": "Änderungstyp",
        "hcol.device": "Gerätename",
        "hcol.mac": "MAC-Adresse",
        "hcol.old": "Alter Wert",
        "hcol.new": "Neuer Wert",
        "hcol.desc": "Details",
        # Settings view
        "settings.title": "Einstellungen",
        "settings.card_env": "Netzwerkumgebung — [{env}]",
        "settings.card_env_settings": "Umgebungs-Einstellungen [{env}] — Scan & Daten",
        "settings.card_global": "Globale App-Einstellungen (Alle Umgebungen)",
        "settings.card_scan": "Netzwerkscan & Ports",
        "settings.ports_title": "Zu scannende TCP-Ports",
        "settings.ports_desc": "Kommagetrennte Liste der Ports, die pro aktivem Gerät geprüft werden",
        "settings.apply_ports": "Ports übernehmen",
        "settings.autoscan_title": "Automatischer Hintergrund-Scan",
        "settings.autoscan_desc": "Aktives Subnetz regelmäßig scannen und bei Änderungen benachrichtigen",
        "settings.autoscan_every": "Alle",
        "settings.ext_disc_title": "Erweiterte Geräteerkennung (mDNS, SSDP, NetBIOS & HTTP-Titel)",
        "settings.ext_disc_desc": "Ermittelt Gerätenamen, Modelle und Web-Titel automatisch (deaktivieren für minimale/stille Scans)",
        "settings.card_appearance": "Darstellung & Netzwerkumgebung",
        "settings.env_title": "Netzwerkumgebung (Profil)",
        "settings.env_desc": "Getrennte Gerätedatenbank, Verlauf und Subnetz pro Netzwerk",
        "settings.env_override_note": " (Startvorgabe via DEVICE_MONITOR_ENV)",
        "settings.env_add": "＋ Neu",
        "settings.env_rename": "Umbenennen",
        "settings.env_delete": "Löschen",
        "settings.prune_title": "Offline-Funde bereinigen",
        "settings.prune_desc": "Entfernt nur offline gefundene (ungespeicherte) Einträge, z. B. zufällige MACs — gespeicherte Geräte bleiben erhalten",
        "settings.prune_btn": "Offline-Funde bereinigen...",
        "settings.cleanup_title": "Alle Geräte der Umgebung leeren",
        "settings.cleanup_desc": "Entfernt alle gespeicherten und erkannten Geräte aus der aktiven Umgebung (andere Umgebungen bleiben unverändert)",
        "settings.cleanup_btn": "Alle Geräte leeren...",
        "settings.theme_title": "Design / Theme",
        "settings.theme_desc": "Windows-11-Systemdesign folgen oder Hell / Dunkel erzwingen",
        "settings.lang_title": "Sprache / Language",
        "settings.lang_desc": "Windows-Anzeigesprache folgen oder Deutsch / English wählen",
        "settings.card_util": "Benachrichtigungen & Datenverwaltung",
        "settings.toast_title": "Windows-11-Benachrichtigungen",
        "settings.toast_desc": "Native Hinweise anzeigen, wenn Geräte online/offline gehen oder IP/Ports ändern",
        "settings.enabled": "Aktiviert",
        "settings.test_alert": "Test-Hinweis",
        "settings.io_title": "Geräte importieren / exportieren",
        "settings.io_desc": "Stammdaten (MAC, Name, IP, Standort, Notizen) als CSV oder JSON sichern/übertragen",
        "settings.export": "Exportieren...",
        "settings.import": "Importieren...",
        # About view
        "about.title": "Über Netzwerk-Gerätemonitor",
        "about.card": "Build- & Laufzeit-Nachverfolgbarkeit",
        "about.copy_info": "Systeminfo kopieren",
        "about.open_config": "Konfigurationsordner öffnen",
        "about.open_log": "Log-Ordner öffnen",
        "about.view_license": "Lizenz anzeigen",
        "about.source_repo": "Quellcode (GitHub)",
        "about.check_updates": "Nach Updates suchen",
        "about.checking_updates": "Prüfe...",
        "about.update_title": "Nach Updates suchen",
        "about.update_latest": "Du verwendest bereits die aktuellste Version (v{current}).",
        "about.update_available": "Eine neue Version (v{latest}) ist verfügbar (installiert: v{current}).\n\nGitHub-Release-Seite jetzt im Browser öffnen?",
        "about.update_error": "Update-Prüfung fehlgeschlagen:\n{err}",
        "about.license_summary": "MIT-Lizenz · Copyright (c) 2026 alos-source",
        "about.license_title": "MIT-Lizenz",
        "about.close": "Schließen",
        "about.temp_config": "(Temporär — nur im Arbeitsspeicher, wird beim Schließen geleert)",
        "about.shortcuts_card": "Tastenkürzel",
        "shortcut.scan": "Netzwerk scannen",
        "shortcut.rescan": "Ausgewähltes Gerät neu prüfen",
        "shortcut.filter": "Such-/Filterfeld fokussieren",
        "shortcut.new_device": "Neues Gerät anlegen",
        "shortcut.save": "Gerätedetails speichern",
        "shortcut.toggle_details": "Gerätedetails-Leiste ein-/ausblenden",
        "shortcut.escape": "Aktiven Scan abbrechen oder Filter leeren",
        "shortcut.views": "Ansicht wechseln (Geräte, Verlauf, Einstellungen, Info)",
        # Status bar & common messages
        "status.ready": "Bereit",
        "status.ready_ip": "Bereit (Lokale IP: {ip})",
        "status.ready_env_hint": "Bereit (Lokale IP: {ip}) — Subnetz von '{env}' ({subnet}) erkannt; auf [{active}] klicken zum Wechseln.",
        "status.cancel": "✕ Abbrechen",
        "status.copied_build": "Build- & Systeminfo in die Zwischenablage kopiert.",
        "status.copied_val": "'{val}' in die Zwischenablage kopiert.",
        "status.theme_set": "Design auf {mode} ({resolved}) gesetzt.",
        "status.lang_set": "Sprache auf {mode} umgestellt.",
        "status.scan_cancelled": "Netzwerkscan abgebrochen.",
        "status.cancelling_scan": "Netzwerkscan wird abgebrochen...",
        "status.cancelling_rescan": "Geräteprüfung wird abgebrochen...",
        "status.scan_done_changes": "Scan abgeschlossen: {online} online, {changes} Änderung(en) erkannt.",
        "status.scan_done_none": "Scan abgeschlossen: {online} aktive Geräte (keine Änderungen).",
        "status.scan_failed": "Scan fehlgeschlagen: {err}",
        "status.rescanning": "Prüfe {name} ({ip})...",
        "status.rescan_done": "{ip} geprüft: {state} (Ports: {ports})",
        "status.rescan_cancelled": "Prüfung für {ip} abgebrochen.",
        "status.rescan_failed": "Prüfung für {ip} fehlgeschlagen: {err}",
        "status.ping_ok": "Ping {ip}: {latency}",
        "status.ping_fail": "Ping {ip}: Keine Antwort (Zeitüberschreitung)",
        "status.ping_terminal": "Dauerping (ping -t) für {ip} gestartet.",
        "status.switched_temp": "In [Temporary]-Sitzung gewechselt (startet leer; wird beim Schließen geleert).",
        "status.switched_env": "In Umgebung [{env}] gewechselt ({count} Gerät(e)).",
        "status.saved_device": "Gerät '{name}' [{mac}] gespeichert",
        "status.deleted_device": "Gerät {mac} gelöscht",
        "status.ack_all": "Alle Änderungshinweise bestätigt.",
        "status.cleared_env": "{count} Gerät(e) aus Umgebung [{env}] entfernt.",
        "status.pruned_env": "{count} offline gefundene(s) Gerät(e) aus [{env}] entfernt.",
        "status.env_added": "Umgebung [{env}] erstellt und aktiviert.",
        "status.env_renamed": "Umgebung [{old}] in [{new}] umbenannt.",
        "status.env_deleted": "Umgebung [{env}] gelöscht.",
        "status.autoscan_skipped": "Auto-Scan übersprungen: '{subnet}' passt nicht zu [{env}] ({existing}).",
        # Validation & Dialogs
        "err.name_required": "Gerätename ist erforderlich.",
        "err.mac_invalid": "Gültige MAC-Adresse eingeben (z. B. AA:BB:CC:DD:EE:FF).",
        "err.ip_invalid": "'{ip}' ist keine gültige IPv4-Adresse.",
        "err.subnet_invalid": "Ungültiges IPv4-CIDR (z. B. 192.168.1.0/24).",
        "err.fix_fields": "Bitte markierte Formularfelder korrigieren.",
        "err.ports_invalid": "Ungültige(r) Port(s): {tokens} (1–65535).",
        "err.ports_empty": "Mindestens einen gültigen TCP-Port (1–65535) eingeben.",
        "dlg.delete_title": "Gerät löschen",
        "dlg.delete_msg": "'{name}' ({mac}) aus der Datenbank entfernen?",
        "dlg.clear_hist_title": "Änderungsverlauf leeren",
        "dlg.clear_hist_msg": "Alle Einträge im Änderungsverlauf löschen?",
        "dlg.cleanup_title": "Umgebung bereinigen",
        "dlg.env_add_title": "Neue Umgebung",
        "dlg.env_add_prompt": "Name für die neue Netzwerkumgebung eingeben:",
        "dlg.env_rename_title": "Umgebung umbenennen",
        "dlg.env_rename_prompt": "Neuen Namen für '{env}' eingeben:",
        "dlg.env_delete_title": "Umgebung löschen",
        "dlg.env_delete_confirm": (
            "Umgebung '{env}' und ihre gespeicherte Gerätedatenbank löschen?\n\n"
            "Diese Aktion kann nicht rückgängig gemacht werden."
        ),
        "dlg.cleanup_empty": "Die Umgebung '{env}' enthält bereits keine Geräte.",
        "dlg.cleanup_confirm": (
            "Alle {count} Gerät(e) aus der Umgebung '{env}' entfernen?\n\n"
            "Andere Umgebungen und deren Gerätelisten bleiben unverändert.\n"
            "Diese Aktion kann nicht rückgängig gemacht werden."
        ),
        "dlg.prune_title": "Offline-Funde bereinigen",
        "dlg.prune_empty": "Es gibt keine offline gefundenen (ungespeicherten) Geräte in '{env}'.",
        "dlg.prune_confirm": (
            "{count} offline gefundene (ungespeicherte) Gerät(e) aus '{env}' entfernen?\n\n"
            "Gespeicherte und aktuell online befindliche Geräte bleiben unverändert."
        ),
        "dlg.mismatch_title": "Abweichendes Subnetz",
        "dlg.mismatch_tip": "\nHinweis: '{subnet}' entspricht deiner gespeicherten Umgebung '{env}'.",
        "dlg.mismatch_msg": (
            "Das Ziel-Subnetz '{subnet}' passt nicht zu den vorhandenen Geräten in "
            "'{active}' ({existing}).{tip}\n\n"
            "• Ja = In [Temporary] wechseln und dort scannen ('{active}' bleibt sauber)\n"
            "• Nein = Trotzdem in '{active}' scannen\n"
            "• Abbrechen = Scan abbrechen"
        ),
        "dlg.export_empty_title": "Keine Geräte",
        "dlg.export_empty_msg": "Derzeit gibt es keine Geräte zum Exportieren.",
        "dlg.export_scope_title": "Exportumfang",
        "dlg.export_scope_msg": (
            "NUR gespeicherte Geräte aus der Datenbank exportieren?\n\n"
            "• Ja = Nur gespeicherte Geräte exportieren\n"
            "• Nein = Alle Geräte exportieren (Gespeichert + Erkannt)\n"
            "• Abbrechen = Export abbrechen"
        ),
        "dlg.export_title": "Gerätedaten exportieren ({env})",
        "dlg.export_ok_title": "Export erfolgreich",
        "dlg.export_ok_msg": "{count} Gerät(e) exportiert nach:\n{path}",
        "dlg.export_err_title": "Exportfehler",
        "dlg.export_err_msg": "Export fehlgeschlagen:\n{err}",
        "dlg.import_title": "Gerätedaten importieren ({env})",
        "dlg.import_ok_title": "Import abgeschlossen",
        "dlg.import_ok_msg": (
            "Gerätedaten erfolgreich importiert:\n\n"
            "• Neu hinzugefügt: {added} Gerät(e)\n"
            "• Aktualisiert: {updated} Gerät(e)"
        ),
        "dlg.import_err_title": "Importfehler",
        "dlg.import_err_msg": "Import aus {path} fehlgeschlagen:\n{err}",
        "status.exported": "{count} Gerät(e) nach {path} exportiert.",
        "status.imported": "Geräte importiert: {added} neu, {updated} aktualisiert.",
        "ctx.wol": "⚡  Wake-on-LAN senden ({mac})",
        "ctx.rdp": "🖥  RDP-Verbindung öffnen ({ip}:{port})",
        "ctx.ssh": "💻  SSH-Terminal öffnen ({ip}:{port})",
        "ctx.open_url": "{icon}  {url} öffnen  (Port {port})",
        "ctx.open_all_web": "🚀  Alle {count} Web-Ports im Browser öffnen",
        "ctx.open_http": "🌐  http://{ip} öffnen",
        "ctx.open_https": "🔒  https://{ip} öffnen",
        "ctx.ping_t": "📶  Dauerping öffnen (ping -t {ip})",
        "ctx.copy_cell": "📋  {col} kopieren ({preview})",
        "ctx.copy_row": "📋  Zeile kopieren (Tab-getrennt)",
        "ctx.copy_ip": "📋  IP-Adresse kopieren ({ip})",
        "ctx.copy_mac": "📋  MAC-Adresse kopieren ({mac})",
        "ctx.copy_all": "📋  Alle sichtbaren Zeilen kopieren (mit Kopfzeile)",
    },
}


def tr(key: str, lang: str = "en", **kwargs: Any) -> str:
    """Translate `key` into `lang` ('en' or 'de') with fallback to English."""
    catalog = TRANSLATIONS.get(lang) or TRANSLATIONS["en"]
    template = catalog.get(key) or TRANSLATIONS["en"].get(key) or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template


_RE_WENT_OFFLINE = re.compile(r"^Went Offline \(last IP: (.+)\)$")
_RE_NOW_ONLINE = re.compile(r"^Now Online at (.+)$")
_RE_NEW_DEVICE = re.compile(r"^New device discovered at (.+?)( \[👑 Active DHCP Server\]| \[DHCP Server\])?$")
_RE_KNOWN_FROM_ENV = re.compile(r"^Known from \[(.+?)\] at (.+?)( \[👑 Active DHCP Server\]| \[DHCP Server\])?$")
_RE_MULTI_DHCP = re.compile(r"^⚠ Multiple DHCP Servers active \((\d+)\)!$")


def localize_change_summary(summary: str, lang: str = "en") -> str:
    """Localize canonical English `last_change_summary` strings for display."""
    if not summary or lang != "de":
        return summary

    translated_parts: list[str] = []
    for raw_part in summary.split(" | "):
        part = raw_part.strip()
        if part == "Came Online":
            translated_parts.append("Wieder online")
        elif part == "👑 Active DHCP Server":
            translated_parts.append("👑 Aktiver DHCP-Server")
        elif part == "DHCP Server inactive":
            translated_parts.append("DHCP-Server inaktiv")
        elif (m := _RE_WENT_OFFLINE.match(part)) is not None:
            ip_val = "k. A." if m.group(1) == "N/A" else m.group(1)
            translated_parts.append(f"Offline gegangen (letzte IP: {ip_val})")
        elif (m := _RE_NOW_ONLINE.match(part)) is not None:
            translated_parts.append(f"Jetzt online unter {m.group(1)}")
        elif (m := _RE_NEW_DEVICE.match(part)) is not None:
            dhcp_tag = " [👑 Aktiver DHCP-Server]" if m.group(2) else ""
            translated_parts.append(f"Neues Gerät erkannt unter {m.group(1)}{dhcp_tag}")
        elif (m := _RE_KNOWN_FROM_ENV.match(part)) is not None:
            dhcp_tag = " [👑 Aktiver DHCP-Server]" if m.group(3) else ""
            translated_parts.append(
                f"Bekannt aus [{m.group(1)}] unter {m.group(2)}{dhcp_tag}"
            )
        elif (m := _RE_MULTI_DHCP.match(part)) is not None:
            translated_parts.append(f"⚠ Mehrere DHCP-Server aktiv ({m.group(1)})!")
        elif part.startswith("Ports: "):
            ports_part = (
                part.replace("+opened ", "+geöffnet ")
                .replace("-closed ", "-geschlossen ")
            )
            translated_parts.append(ports_part)
        else:
            translated_parts.append(part)
    return " | ".join(translated_parts)


_RE_PINGING = re.compile(r"^Pinging (\d+) addresses in (.+)\.\.\.$")
_RE_DISCOVERING = re.compile(r"^Discovering devices \((\d+)/(\d+)\)\.\.\.$")
_RE_SCANNING_PORTS = re.compile(r"^Scanning ports on (.+) \((\d+)/(\d+)\)\.\.\.$")
_RE_SCAN_COMPLETE = re.compile(r"^Scan complete: (\d+) active devices found\.$")


def localize_scan_progress(msg: str, lang: str = "en") -> str:
    """Localize scanner progress status strings for display in the status bar."""
    if not msg or lang != "de":
        return msg
    if msg == "Reading Windows ARP table & detecting DHCP servers...":
        return "Lese Windows-ARP-Tabelle & erkenne DHCP-Server..."
    if msg == "Scan finished (0 devices found).":
        return "Scan abgeschlossen (0 Geräte gefunden)."
    if (m := _RE_PINGING.match(msg)) is not None:
        return f"Pinge {m.group(1)} Adressen in {m.group(2)}..."
    if (m := _RE_DISCOVERING.match(msg)) is not None:
        return f"Suche Geräte ({m.group(1)}/{m.group(2)})..."
    if (m := _RE_SCANNING_PORTS.match(msg)) is not None:
        return f"Scanne Ports auf {m.group(1)} ({m.group(2)}/{m.group(3)})..."
    if (m := _RE_SCAN_COMPLETE.match(msg)) is not None:
        return f"Scan abgeschlossen: {m.group(1)} aktive Geräte gefunden."
    return msg


def localize_manufacturer(vendor: str, lang: str = "en") -> str:
    """Localize built-in manufacturer fallback labels for display."""
    if not vendor or lang != "de":
        return vendor
    if vendor == "Private / Randomized MAC":
        return "Private / Zufällige MAC"
    if vendor == "Unknown":
        return "Unbekannt"
    return vendor

"""Data models and helper utilities for Device Monitor."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
import re
from typing import Any

from .vendors import get_manufacturer

DEFAULT_PORTS: list[int] = [
    80,
    443,
    8080,
    8443,
    5000,
    5001,
    8000,
    8888,
    9000,
    3000,
    22,
    3389,
]

HTTPS_PORTS: set[int] = {443, 5001, 8443, 9443}
WEB_PORTS: set[int] = {80, 443, 3000, 5000, 5001, 8000, 8080, 8443, 8888, 9000, 9443}
RDP_PORTS: set[int] = {3389}
SSH_PORTS: set[int] = {22}

MAC_HEX_RE = re.compile(r"^[0-9A-F]{12}$")


def normalize_mac(raw_mac: str) -> str:
    """Normalize any common MAC format (AA-BB-CC..., aabb.ccdd.eeff, etc.) to AA:BB:CC:DD:EE:FF."""
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", raw_mac.strip()).upper()
    if not MAC_HEX_RE.match(cleaned):
        raise ValueError(f"Invalid MAC address format: '{raw_mac}'")
    return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def is_valid_mac(raw_mac: str) -> bool:
    """Return True if raw_mac can be normalized into a valid 6-byte unicast/device MAC."""
    try:
        mac = normalize_mac(raw_mac)
    except ValueError:
        return False
    if mac in {"FF:FF:FF:FF:FF:FF", "00:00:00:00:00:00"}:
        return False
    # Ignore IPv4 multicast MAC range (01:00:5E:xx:xx:xx) and IPv6 multicast (33:33:xx:xx:xx:xx)
    if mac.startswith("01:00:5E:") or mac.startswith("33:33:"):
        return False
    return True


def now_iso() -> str:
    """Return current local timestamp in readable ISO format (YYYY-MM-DD HH:MM:SS)."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def port_to_url(ip: str, port: int) -> str:
    """Build a management URI (http://, https://, rdp://, or ssh://) for a given IP and port."""
    if port in RDP_PORTS:
        return f"rdp://{ip}" if port == 3389 else f"rdp://{ip}:{port}"
    if port in SSH_PORTS:
        return f"ssh://{ip}" if port == 22 else f"ssh://{ip}:{port}"
    scheme = "https" if port in HTTPS_PORTS or str(port).endswith("43") else "http"
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{ip}"
    return f"{scheme}://{ip}:{port}"


@dataclass
class Device:
    """Represents a network device identified by its MAC address."""

    mac: str
    name: str = ""
    saved: bool = False
    ip: str = ""
    hostname: str = ""
    open_ports: list[int] = field(default_factory=list)
    online: bool = False
    is_dhcp_server: bool = False
    first_seen: str = field(default_factory=now_iso)
    last_seen: str = ""
    last_changed: str = ""
    has_unacknowledged_change: bool = False
    last_change_summary: str = ""
    notes: str = ""
    location: str = ""
    is_mobile: bool = False
    latency_ms: float | None = None
    device_info: str = ""

    @property
    def display_name(self) -> str:
        if self.name.strip():
            return self.name.strip()
        if self.hostname.strip():
            return f"({self.hostname.strip()})"
        if self.device_info.strip():
            return f"({self.device_info.strip()})"
        return "<Unnamed Device>"

    @property
    def manufacturer(self) -> str:
        return get_manufacturer(self.mac)

    def web_urls(self) -> list[tuple[int, str]]:
        """Return (port, url) pairs for open ports suitable for web management."""
        if not self.ip:
            return []
        urls: list[tuple[int, str]] = []
        # Prioritize known web ports in preferred order, then any other open ports
        sorted_ports = sorted(
            self.open_ports,
            key=lambda p: (0 if p in WEB_PORTS else 1, p),
        )
        for port in sorted_ports:
            urls.append((port, port_to_url(self.ip, port)))
        return urls

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Device:
        return cls(
            mac=normalize_mac(data["mac"]),
            name=str(data.get("name", "")),
            saved=bool(data.get("saved", False)),
            ip=str(data.get("ip", "")),
            hostname=str(data.get("hostname", "")),
            open_ports=sorted(int(p) for p in data.get("open_ports", [])),
            online=bool(data.get("online", False)),
            is_dhcp_server=bool(data.get("is_dhcp_server", False)),
            first_seen=str(data.get("first_seen", now_iso())),
            last_seen=str(data.get("last_seen", "")),
            last_changed=str(data.get("last_changed", "")),
            has_unacknowledged_change=bool(data.get("has_unacknowledged_change", False)),
            last_change_summary=str(data.get("last_change_summary", "")),
            notes=str(data.get("notes", "")),
            location=str(data.get("location", "")),
            is_mobile=bool(data.get("is_mobile", False)),
            latency_ms=(
                float(data["latency_ms"])
                if data.get("latency_ms") is not None
                else None
            ),
            device_info=str(data.get("device_info", "")),
        )


@dataclass
class ChangeEvent:
    """Represents a parameter change detected on a device."""

    timestamp: str
    mac: str
    device_name: str
    change_type: str  # NEW_DEVICE, IP_CHANGED, PORTS_CHANGED, STATUS_CHANGED, DEVICE_UPDATED
    old_value: str
    new_value: str
    description: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChangeEvent:
        return cls(
            timestamp=str(data.get("timestamp", now_iso())),
            mac=str(data.get("mac", "")),
            device_name=str(data.get("device_name", "")),
            change_type=str(data.get("change_type", "")),
            old_value=str(data.get("old_value", "")),
            new_value=str(data.get("new_value", "")),
            description=str(data.get("description", "")),
        )


@dataclass
class AppSettings:
    """User-configurable settings and UI state persisted across sessions."""

    ports: list[int] = field(default_factory=lambda: list(DEFAULT_PORTS))
    scan_interval_sec: int = 300
    auto_scan_enabled: bool = False
    extended_discovery: bool = True
    toast_notifications: bool = True
    notify_unsaved_devices: bool = True
    subnet: str = ""  # Empty means auto-detect local /24 subnet
    gateway_mac: str = ""  # Optional default-gateway router MAC to distinguish identical subnets
    filter_saved_only: bool = False
    filter_online_only: bool = False
    filter_changed_only: bool = False
    search_query: str = ""
    sort_col: str = "ip"
    sort_desc: bool = False
    selected_mac: str = ""
    window_geometry: str = "1340x820"
    window_maximized: bool = False
    nav_collapsed: bool = False
    inspector_visible: bool = True
    hidden_columns: list[str] = field(default_factory=lambda: ["ping"])
    column_order: list[str] = field(default_factory=list)
    history_search_query: str = ""
    history_type_filter: str = "ALL"
    history_sort_col: str = "time"
    history_sort_desc: bool = True
    history_hidden_columns: list[str] = field(default_factory=list)
    history_column_order: list[str] = field(default_factory=list)
    environment: str = "Home"
    theme_mode: str = "System"
    language: str = "System"
    last_export_dir: str = ""
    last_import_dir: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> AppSettings:
        if not isinstance(data, dict):
            return cls()
        raw_ports = data.get("ports", DEFAULT_PORTS)
        ports: list[int] = []
        if isinstance(raw_ports, list):
            for p in raw_ports:
                try:
                    val = int(p)
                    if 1 <= val <= 65535:
                        ports.append(val)
                except (TypeError, ValueError):
                    continue
        ports = sorted(set(ports)) if ports else list(DEFAULT_PORTS)

        try:
            scan_interval_sec = max(15, int(data.get("scan_interval_sec", 300)))
        except (TypeError, ValueError):
            scan_interval_sec = 300

        raw_hidden = data.get("hidden_columns", ["ping"])
        hidden_columns = (
            [str(c) for c in raw_hidden if str(c).strip()]
            if isinstance(raw_hidden, list)
            else ["ping"]
        )
        raw_col_order = data.get("column_order", [])
        column_order = (
            [str(c) for c in raw_col_order if str(c).strip()]
            if isinstance(raw_col_order, list)
            else []
        )
        raw_hist_hidden = data.get("history_hidden_columns", [])
        history_hidden_columns = (
            [str(c) for c in raw_hist_hidden if str(c).strip()]
            if isinstance(raw_hist_hidden, list)
            else []
        )
        raw_hist_order = data.get("history_column_order", [])
        history_column_order = (
            [str(c) for c in raw_hist_order if str(c).strip()]
            if isinstance(raw_hist_order, list)
            else []
        )
        raw_env = str(data.get("environment", "Home") or "Home").strip().lower()
        env_map = {
            "home": "Home",
            "local": "Home",
            "prod": "Home",
            "lab": "Lab",
            "test": "Lab",
            "office": "Office",
            "temporary": "Temporary",
            "temp": "Temporary",
        }
        environment = env_map.get(raw_env, "Home")
        raw_theme = str(data.get("theme_mode", "System") or "System").strip().lower()
        theme_map = {"system": "System", "light": "Light", "dark": "Dark"}
        theme_mode = theme_map.get(raw_theme, "System")
        raw_lang = str(data.get("language", "System") or "System").strip().lower()
        lang_map = {
            "system": "System",
            "auto": "System",
            "english": "English",
            "en": "English",
            "deutsch": "Deutsch",
            "german": "Deutsch",
            "de": "Deutsch",
        }
        language = lang_map.get(raw_lang, "System")

        return cls(
            ports=ports,
            scan_interval_sec=scan_interval_sec,
            auto_scan_enabled=bool(data.get("auto_scan_enabled", False)),
            extended_discovery=bool(data.get("extended_discovery", True)),
            toast_notifications=bool(data.get("toast_notifications", True)),
            notify_unsaved_devices=bool(data.get("notify_unsaved_devices", True)),
            subnet=str(data.get("subnet", "")).strip(),
            gateway_mac=str(data.get("gateway_mac", "")).strip().upper(),
            filter_saved_only=bool(data.get("filter_saved_only", False)),
            filter_online_only=bool(data.get("filter_online_only", False)),
            filter_changed_only=bool(data.get("filter_changed_only", False)),
            search_query=str(data.get("search_query", "")),
            sort_col=str(data.get("sort_col", "ip") or "ip"),
            sort_desc=bool(data.get("sort_desc", False)),
            selected_mac=str(data.get("selected_mac", "")),
            window_geometry=str(data.get("window_geometry", "1340x820") or "1340x820"),
            window_maximized=bool(data.get("window_maximized", False)),
            nav_collapsed=bool(data.get("nav_collapsed", False)),
            inspector_visible=bool(data.get("inspector_visible", True)),
            hidden_columns=hidden_columns,
            column_order=column_order,
            history_search_query=str(data.get("history_search_query", "")),
            history_type_filter=str(data.get("history_type_filter", "ALL") or "ALL"),
            history_sort_col=str(data.get("history_sort_col", "time") or "time"),
            history_sort_desc=bool(data.get("history_sort_desc", True)),
            history_hidden_columns=history_hidden_columns,
            history_column_order=history_column_order,
            environment=environment,
            theme_mode=theme_mode,
            language=language,
            last_export_dir=str(data.get("last_export_dir", "") or "").strip(),
            last_import_dir=str(data.get("last_import_dir", "") or "").strip(),
        )


"""Windows 11 Desktop GUI for Network Device Monitor."""

from __future__ import annotations

import ctypes
import ipaddress
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk
import webbrowser

THEME_MODES: tuple[str, ...] = ("System", "Light", "Dark")

LIGHT_PALETTE: dict[str, str] = {
    "bg": "#F3F3F3",
    "surface": "#FFFFFF",
    "surface_alt": "#F9FAFB",
    "field_bg": "#FFFFFF",
    "fg": "#1A1A1A",
    "fg_muted": "#5C5C5C",
    "border": "#E2E2E2",
    "accent": "#0067C0",
    "accent_hover": "#1975C5",
    "accent_fg": "#FFFFFF",
    "btn_bg": "#FFFFFF",
    "btn_hover": "#F0F0F0",
    "btn_disabled_fg": "#999999",
    "select_bg": "#0067C0",
    "select_fg": "#FFFFFF",
    "nav_hover": "#EAEAEA",
    "nav_active_bg": "#E1EFFA",
    "nav_active_fg": "#005A9E",
    "error": "#C42B1C",
    "success": "#0F7B0F",
    "warning": "#9D5D00",
    "row_even_bg": "#FFFFFF",
    "row_odd_bg": "#F7F8FA",
    "row_fg": "#1A1A1A",
    "row_offline_fg": "#7A7A7A",
    "row_changed_bg": "#FFF4CE",
    "row_changed_fg": "#5C4300",
    "hist_ip_bg": "#FFF4CE",
    "hist_ip_fg": "#1A1A1A",
    "hist_ports_bg": "#E6F4FE",
    "hist_ports_fg": "#1A1A1A",
    "hist_status_bg": "#FDECEA",
    "hist_status_fg": "#1A1A1A",
    "hist_new_bg": "#E9F7EC",
    "hist_new_fg": "#1A1A1A",
    "hist_dhcp_bg": "#F0EBFE",
    "hist_dhcp_fg": "#1A1A1A",
    "hist_conflict_bg": "#FADBD8",
    "hist_conflict_fg": "#1A1A1A",
}

DARK_PALETTE: dict[str, str] = {
    "bg": "#202020",
    "surface": "#2B2B2B",
    "surface_alt": "#262626",
    "field_bg": "#1F1F1F",
    "fg": "#F3F3F3",
    "fg_muted": "#A8A8A8",
    "border": "#3A3A3A",
    "accent": "#4CC2FF",
    "accent_hover": "#62CAFF",
    "accent_fg": "#000000",
    "btn_bg": "#333333",
    "btn_hover": "#3E3E3E",
    "btn_disabled_fg": "#777777",
    "select_bg": "#005A9E",
    "select_fg": "#FFFFFF",
    "nav_hover": "#2F2F2F",
    "nav_active_bg": "#2D3A46",
    "nav_active_fg": "#70CEFF",
    "error": "#FF99A4",
    "success": "#6CCB5F",
    "warning": "#FCE100",
    "row_even_bg": "#1F1F1F",
    "row_odd_bg": "#252525",
    "row_fg": "#F3F3F3",
    "row_offline_fg": "#8E8E8E",
    "row_changed_bg": "#433519",
    "row_changed_fg": "#FCE100",
    "hist_ip_bg": "#433519",
    "hist_ip_fg": "#FCE100",
    "hist_ports_bg": "#1A3242",
    "hist_ports_fg": "#7CD4FD",
    "hist_status_bg": "#3F1D21",
    "hist_status_fg": "#FF99A4",
    "hist_new_bg": "#1C3323",
    "hist_new_fg": "#8CE99A",
    "hist_dhcp_bg": "#302344",
    "hist_dhcp_fg": "#D0BFFF",
    "hist_conflict_bg": "#4A181F",
    "hist_conflict_fg": "#FFA8B2",
}


def detect_windows_dark_mode() -> bool:
    """Return True if Windows 11/10 user preference is set to Dark Mode for apps."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def apply_windows_titlebar_theme(root: tk.Tk, dark: bool) -> None:
    """Apply Windows 11/10 immersive dark or light titlebar via DwmSetWindowAttribute."""
    if sys.platform != "win32":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if not hwnd:
            hwnd = root.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE == 20 (Win11 / Win10 20H1+), fallback 19
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_int(attr),
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if res == 0:
                break
    except Exception:
        pass

from .build_info import (
    BuildInfo,
    ENVIRONMENTS,
    VALID_ENVIRONMENTS,
    configure_logging,
    detect_environment,
    get_app_data_dir,
    get_build_info,
    get_resource_dir,
    is_temporary_environment,
    normalize_environment,
)
from .database import (
    DeviceDatabase,
    add_environment_profile,
    delete_environment_profile,
    find_environment_for_subnet,
    get_db_path_for_environment,
    get_device_environment_sightings,
    list_environment_names,
    load_active_environment,
    rename_environment_profile,
    save_active_environment,
)
from .i18n import (
    LANGUAGE_MODES,
    localize_change_summary,
    localize_manufacturer,
    localize_scan_progress,
    normalize_language_mode,
    resolve_language_code,
    tr,
)
from .models import (
    RDP_PORTS,
    SSH_PORTS,
    ChangeEvent,
    Device,
    is_valid_mac,
    normalize_mac,
)
from .notifier import send_windows_toast
from .scanner import (
    _ping_host,
    detect_dhcp_servers,
    detect_local_ip_and_subnet,
    list_local_ipv4_adapters,
    scan_device_ports,
    scan_network,
    send_wol_magic_packet,
)
from .vendors import is_randomized_mac

INTERVAL_OPTIONS: dict[str, int] = {
    "1 min": 60,
    "2 min": 120,
    "5 min": 300,
    "10 min": 600,
    "15 min": 900,
    "30 min": 1800,
}

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("devices", "⊞", "Devices"),
    ("history", "◷", "History"),
    ("settings", "⚙", "Settings"),
    ("about", "ⓘ", "About"),
]

NAV_WIDTH_EXPANDED = 192
NAV_WIDTH_COLLAPSED = 64
STATUS_BAR_HEIGHT = 28

DEVICE_TABLE_COLUMNS: list[tuple[str, str, int]] = [
    ("status", "Status", 135),
    ("saved", "DB", 75),
    ("name", "Device Name", 145),
    ("location", "Location", 125),
    ("mac", "MAC Address", 130),
    ("vendor", "Manufacturer", 140),
    ("ip", "IP Address", 108),
    ("ports", "Open Ports", 115),
    ("web", "Web-Management", 210),
    ("change", "Latest Change / Seen", 190),
]

HISTORY_TABLE_COLUMNS: list[tuple[str, str, int]] = [
    ("time", "Timestamp", 150),
    ("type", "Change Type", 130),
    ("device", "Device Name", 150),
    ("mac", "MAC Address", 140),
    ("old", "Previous Value", 150),
    ("new", "New Value", 150),
    ("desc", "Details", 380),
]

HISTORY_TYPE_FILTERS: tuple[str, ...] = (
    "ALL",
    "IP_CHANGED",
    "PORTS_CHANGED",
    "STATUS_CHANGED",
    "NEW_DEVICE",
    "DHCP_CHANGED",
    "DHCP_CONFLICT",
    "DEVICE_ADDED",
    "DEVICE_RENAMED",
    "DEVICE_REMOVED",
)


def enable_high_dpi() -> None:
    """Enable Windows 11 Per-Monitor V2 High-DPI scaling."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class DeviceMonitorApp:
    """Main Tkinter/ttk application window for monitoring network devices on Windows 11."""

    def __init__(self, root: tk.Tk, db: DeviceDatabase | None = None) -> None:
        self.root = root
        if db is None:
            self._env_base_dir: Path = get_app_data_dir()
            active_env = detect_environment(load_active_environment(self._env_base_dir))
            is_temp = is_temporary_environment(active_env)
            self.db = DeviceDatabase(
                get_db_path_for_environment(active_env, base_dir=self._env_base_dir),
                temporary=is_temp,
            )
            self.db.settings.environment = active_env
        else:
            self.db = db
            self._env_base_dir = self.db.db_path.parent
            active_env = (
                "Temporary"
                if self.db.temporary
                else detect_environment(self.db.settings.environment)
            )
            self.db.settings.environment = active_env
        self._active_environment: str = active_env
        self._theme_mode: str = self.db.settings.theme_mode or "System"
        self._language_mode: str = normalize_language_mode(self.db.settings.language)
        self._lang: str = resolve_language_code(self._language_mode)
        self._is_dark_mode: bool = self._resolve_dark_mode(self._theme_mode)
        self._palette: dict[str, str] = DARK_PALETTE if self._is_dark_mode else LIGHT_PALETTE
        self._surface_cards: list[tk.Frame] = []
        self._kpi_tiles: dict[str, dict[str, object]] = {}
        self._last_kpi_state: tuple | None = None
        self._switching_env: bool = False
        self.root.title(self._t("app.title"))
        self._apply_app_icon()
        self.root.minsize(1024, 680)
        self._restore_window_geometry()

        self._closed = False
        self._is_scanning = False
        self._is_rescanning = False
        self._cancel_scan = False
        self._cancel_rescan = False
        self._suppress_tree_select = False
        self._web_buttons_state: tuple | None = None
        self._auto_scan_after_id: str | None = None
        self._selected_mac: str | None = self.db.settings.selected_mac or None
        self._sort_col: str = self.db.settings.sort_col or "ip"
        self._sort_desc: bool = self.db.settings.sort_desc
        self._hist_sort_col: str = self.db.settings.history_sort_col or "time"
        self._hist_sort_desc: bool = bool(self.db.settings.history_sort_desc)
        self._nav_collapsed: bool = bool(self.db.settings.nav_collapsed)
        self._active_view: str = "devices"

        self.local_ip: str = ""
        self.default_subnet: str = self.db.settings.subnet

        tk_ver = ""
        try:
            tk_ver = str(self.root.tk.call("info", "patchlevel"))
        except Exception:
            pass
        self._tk_version = tk_ver
        config_display = (
            self._t("about.temp_config")
            if self.db.temporary
            else self.db.db_path
        )
        self.build_info: BuildInfo = get_build_info(
            tk_version=tk_ver,
            config_path=config_display,
            environment=self.db.settings.environment,
        )
        self.logger = configure_logging(self.build_info)

        self._configure_styles()
        self._build_ui()
        self._bind_keyboard_shortcuts()
        self._switch_view("devices")
        self._refresh_device_table()
        self._refresh_history_table()
        if self._selected_mac and self._selected_mac in self.db.devices:
            dev = self.db.devices[self._selected_mac]
            self._populate_form(dev)
            self._render_web_buttons(dev)
        self._schedule_auto_scan_if_enabled()
        self._detect_local_network_async()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Safe UI-Thread Marshalling & Window Geometry
    # ------------------------------------------------------------------

    def _t(self, key: str, **kwargs: object) -> str:
        return tr(key, self._lang, **kwargs)

    def _device_columns_meta(self) -> list[tuple[str, str, int]]:
        return [
            (col, self._t(f"col.{col}"), width)
            for col, _label, width in DEVICE_TABLE_COLUMNS
        ]

    def _history_columns_meta(self) -> list[tuple[str, str, int]]:
        return [
            (col, self._t(f"hcol.{col}"), width)
            for col, _label, width in HISTORY_TABLE_COLUMNS
        ]

    def _run_on_ui(self, func: object, *args: object) -> None:
        if self._closed:
            return
        try:
            self.root.after(0, func, *args)
        except (tk.TclError, RuntimeError):
            pass

    def _apply_app_icon(self) -> None:
        icon_path = get_resource_dir() / "assets" / "app_icon.ico"
        if icon_path.is_file():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except Exception:
                pass

    def _restore_window_geometry(self) -> None:
        raw_geom = (self.db.settings.window_geometry or "").strip()
        if not re.match(r"^\d+x\d+([+-]\d+[+-]\d+)?$", raw_geom):
            raw_geom = "1340x820"
        try:
            self.root.geometry(raw_geom)
        except Exception:
            self.root.geometry("1340x820")
        if self.db.settings.window_maximized:
            try:
                self.root.state("zoomed")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Typography & Theme Styles
    # ------------------------------------------------------------------

    def _resolve_fonts(self) -> tuple[str, str]:
        try:
            available = set(tkfont.families(self.root))
        except Exception:
            available = set()

        ui_family = "Segoe UI"
        for candidate in ("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"):
            if candidate in available:
                ui_family = candidate
                break

        mono_family = "Consolas"
        for candidate in ("Cascadia Mono", "Consolas", "Courier New"):
            if candidate in available:
                mono_family = candidate
                break

        return ui_family, mono_family

    def _resolve_dark_mode(self, mode: str) -> bool:
        norm = (mode or "System").strip().lower()
        if norm == "dark":
            return True
        if norm == "light":
            return False
        return detect_windows_dark_mode()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        pal = self._palette

        if self._is_dark_mode:
            if "clam" in style.theme_names():
                style.theme_use("clam")
        else:
            if "vista" in style.theme_names():
                style.theme_use("vista")
            elif "clam" in style.theme_names():
                style.theme_use("clam")

        self.ui_font_family, self.mono_font_family = self._resolve_fonts()

        self.font_body = (self.ui_font_family, 10)
        self.font_body_bold = (self.ui_font_family, 10, "bold")
        self.font_title = (self.ui_font_family, 16, "bold")
        self.font_card_title = (self.ui_font_family, 11, "bold")
        self.font_kpi_value = (self.ui_font_family, 15, "bold")
        self.font_small = (self.ui_font_family, 9)
        self.font_small_bold = (self.ui_font_family, 9, "bold")
        self.font_mono = (self.mono_font_family, 9)
        self.font_mono_small = (self.mono_font_family, 8)

        self.root.option_add("*Font", self.font_body)
        self.root.configure(bg=pal["bg"])

        if self._is_dark_mode:
            style.configure(
                ".",
                background=pal["bg"],
                foreground=pal["fg"],
                fieldbackground=pal["field_bg"],
                bordercolor=pal["border"],
                darkcolor=pal["bg"],
                lightcolor=pal["surface"],
                troughcolor=pal["field_bg"],
                selectbackground=pal["select_bg"],
                selectforeground=pal["select_fg"],
            )
            style.configure("TFrame", background=pal["bg"])
            style.configure("TLabel", background=pal["bg"], foreground=pal["fg"])
            style.configure(
                "TLabelframe",
                background=pal["bg"],
                bordercolor=pal["border"],
            )
            style.configure(
                "TLabelframe.Label",
                background=pal["bg"],
                foreground=pal["fg"],
            )
            style.configure("TPanedwindow", background=pal["bg"])
            style.configure("Sash", sashthickness=5, background=pal["border"])
            style.configure("TSeparator", background=pal["border"])
            style.configure(
                "TCheckbutton",
                background=pal["bg"],
                foreground=pal["fg"],
                indicatorbackground=pal["field_bg"],
                indicatorforeground=pal["accent"],
            )
            style.map(
                "TCheckbutton",
                background=[("active", pal["bg"])],
                foreground=[("disabled", pal["btn_disabled_fg"])],
            )
            style.configure(
                "TEntry",
                fieldbackground=pal["field_bg"],
                foreground=pal["fg"],
                insertcolor=pal["fg"],
                bordercolor=pal["border"],
            )
            style.configure(
                "TCombobox",
                fieldbackground=pal["field_bg"],
                background=pal["btn_bg"],
                foreground=pal["fg"],
                arrowcolor=pal["fg"],
                bordercolor=pal["border"],
            )
            style.map(
                "TCombobox",
                fieldbackground=[("readonly", pal["field_bg"])],
                foreground=[("readonly", pal["fg"])],
                selectbackground=[("readonly", pal["select_bg"])],
                selectforeground=[("readonly", pal["select_fg"])],
            )
            style.configure(
                "TButton",
                background=pal["btn_bg"],
                foreground=pal["fg"],
                bordercolor=pal["border"],
            )
            style.map(
                "TButton",
                background=[("active", pal["btn_hover"]), ("disabled", pal["bg"])],
                foreground=[("disabled", pal["btn_disabled_fg"])],
            )
            style.configure(
                "TMenubutton",
                background=pal["btn_bg"],
                foreground=pal["fg"],
                arrowcolor=pal["fg"],
                bordercolor=pal["border"],
                padding=(10, 5),
            )
            style.map("TMenubutton", background=[("active", pal["btn_hover"])])
            style.configure(
                "TScrollbar",
                background=pal["btn_bg"],
                troughcolor=pal["field_bg"],
                bordercolor=pal["bg"],
                arrowcolor=pal["fg_muted"],
            )
            style.map("TScrollbar", background=[("active", pal["btn_hover"])])
            style.configure(
                "TProgressbar",
                background=pal["accent"],
                troughcolor=pal["field_bg"],
                bordercolor=pal["border"],
            )
            style.configure(
                "Treeview",
                font=self.font_body,
                rowheight=28,
                background=pal["field_bg"],
                fieldbackground=pal["field_bg"],
                foreground=pal["fg"],
                bordercolor=pal["border"],
            )
            style.configure(
                "Treeview.Heading",
                font=self.font_body_bold,
                background=pal["surface"],
                foreground=pal["fg"],
                bordercolor=pal["border"],
            )
            style.map(
                "Treeview.Heading",
                background=[("active", pal["btn_hover"])],
            )
            style.configure(
                "Mono.Treeview",
                font=self.font_mono,
                rowheight=26,
                background=pal["field_bg"],
                fieldbackground=pal["field_bg"],
                foreground=pal["fg"],
                bordercolor=pal["border"],
            )
            style.configure(
                "Mono.Treeview.Heading",
                font=self.font_body_bold,
                background=pal["surface"],
                foreground=pal["fg"],
                bordercolor=pal["border"],
            )
            style.map(
                "Treeview",
                background=[("selected", pal["select_bg"])],
                foreground=[("selected", pal["select_fg"])],
            )
            style.map(
                "Mono.Treeview",
                background=[("selected", pal["select_bg"])],
                foreground=[("selected", pal["select_fg"])],
            )
            style.configure(
                "Primary.TButton",
                font=self.font_body_bold,
                padding=(12, 5),
                background="#0078D4",
                foreground="#FFFFFF",
                bordercolor="#0078D4",
            )
            style.map(
                "Primary.TButton",
                background=[("active", "#198CE5"), ("disabled", pal["btn_bg"])],
                foreground=[("disabled", pal["btn_disabled_fg"])],
            )
            style.configure(
                "Secondary.TButton",
                font=self.font_body,
                padding=(10, 5),
                background=pal["btn_bg"],
                foreground=pal["fg"],
            )
            style.configure(
                "Web.TButton",
                font=self.font_small_bold,
                padding=(8, 4),
                background=pal["btn_bg"],
                foreground=pal["fg"],
            )
            style.configure(
                "StatusCancel.TButton",
                font=self.font_small,
                padding=(6, 0),
                background=pal["btn_bg"],
                foreground=pal["fg"],
            )
        else:
            style.configure("Treeview", font=self.font_body, rowheight=28)
            style.configure("Treeview.Heading", font=self.font_body_bold)
            style.configure("Mono.Treeview", font=self.font_mono, rowheight=26)
            style.configure("Mono.Treeview.Heading", font=self.font_body_bold)
            style.configure("Primary.TButton", font=self.font_body_bold, padding=(12, 5))
            style.configure("Secondary.TButton", font=self.font_body, padding=(10, 5))
            style.configure("Web.TButton", font=self.font_small_bold, padding=(8, 4))
            style.configure("StatusCancel.TButton", font=self.font_small, padding=(6, 0))

        style.configure(
            "NavToggle.TButton", font=self.font_body_bold, anchor=tk.CENTER, padding=(4, 6)
        )

        # Cards and semantic labels (Elevated Fluent Surface Cards)
        style.configure("CardBody.TFrame", background=pal["surface"])
        style.configure("Card.TFrame", background=pal["surface"])
        style.configure(
            "CardTitle.TLabel",
            font=self.font_card_title,
            background=pal["surface"],
            foreground=pal["fg"],
        )
        style.configure(
            "Card.TLabel",
            font=self.font_body,
            background=pal["surface"],
            foreground=pal["fg"],
        )
        style.configure(
            "CardBold.TLabel",
            font=self.font_body_bold,
            background=pal["surface"],
            foreground=pal["fg"],
        )
        style.configure(
            "CardMuted.TLabel",
            font=self.font_small,
            background=pal["surface"],
            foreground=pal["fg_muted"],
        )
        style.configure(
            "CardMono.TLabel",
            font=self.font_mono,
            background=pal["surface"],
            foreground=pal["fg"],
        )
        style.configure(
            "CardError.TLabel",
            font=self.font_small,
            background=pal["surface"],
            foreground=pal["error"],
        )
        style.configure(
            "CardSuccess.TLabel",
            font=self.font_body_bold,
            background=pal["surface"],
            foreground=pal["success"],
        )
        style.configure(
            "CardWarning.TLabel",
            font=self.font_body_bold,
            background=pal["surface"],
            foreground=pal["warning"],
        )
        style.configure(
            "Card.TCheckbutton",
            background=pal["surface"],
            foreground=pal["fg"],
        )
        style.map(
            "Card.TCheckbutton",
            background=[("active", pal["surface"])],
        )
        style.configure(
            "VersionPill.TLabel",
            font=self.font_mono_small,
            background=pal["nav_active_bg"],
            foreground=pal["nav_active_fg"],
            padding=(8, 3),
        )
        style.configure("PageTitle.TLabel", font=self.font_title)
        style.configure("Summary.TLabel", font=self.font_small_bold)
        style.configure("Muted.TLabel", font=self.font_small, foreground=pal["fg_muted"])
        style.configure("Error.TLabel", font=self.font_small, foreground=pal["error"])
        style.configure("Success.TLabel", font=self.font_body_bold, foreground=pal["success"])
        style.configure("Warning.TLabel", font=self.font_body_bold, foreground=pal["warning"])
        style.configure("Mono.TEntry", font=self.font_mono)
        style.configure("StatusText.TLabel", font=self.font_small)
        style.configure("StatusMono.TLabel", font=self.font_mono_small)
        style.configure("EnvBadge.TLabel", font=self.font_mono_small, padding=(4, 0))

        apply_windows_titlebar_theme(self.root, self._is_dark_mode)

    def _create_surface_card(
        self,
        parent: tk.Widget,
        title: str = "",
        padding: int = 16,
        title_var: tk.StringVar | None = None,
    ) -> tuple[tk.Frame, ttk.Frame]:
        """Create a Windows 11 elevated surface card with a 1px hairline border."""
        pal = self._palette
        outer = tk.Frame(
            parent,
            bg=pal["surface"],
            highlightthickness=1,
            highlightbackground=pal["border"],
            highlightcolor=pal["border"],
            bd=0,
        )
        self._surface_cards.append(outer)
        inner = ttk.Frame(outer, style="CardBody.TFrame", padding=padding)
        inner.pack(fill=tk.BOTH, expand=True)
        if title_var is not None:
            ttk.Label(inner, textvariable=title_var, style="CardTitle.TLabel").pack(
                anchor=tk.W, pady=(0, 10)
            )
        elif title:
            ttk.Label(inner, text=title, style="CardTitle.TLabel").pack(
                anchor=tk.W, pady=(0, 10)
            )
        return outer, inner

    # ------------------------------------------------------------------
    # Three-Part Grid Layout: Nav Rail + Main Workspace + Bottom Status Bar
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.root.rowconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=0)
        self.root.columnconfigure(0, weight=0)
        self.root.columnconfigure(1, weight=1)

        # 1. Left Collapsible Navigation Rail
        self._build_navigation_rail()

        # 2. Main Content Area (uniform 16px padding)
        self.content_host = ttk.Frame(self.root, padding=16)
        self.content_host.grid(row=0, column=1, sticky="nsew")
        self.content_host.rowconfigure(0, weight=1)
        self.content_host.columnconfigure(0, weight=1)

        self._views: dict[str, ttk.Frame] = {}
        self._build_devices_view()
        self._build_history_view()
        self._build_settings_view()
        self._build_about_view()

        # 3. Bottom Status Bar (24-28px height)
        self._build_status_bar()

    def _dpi_scale(self) -> float:
        try:
            return max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)
        except Exception:
            return 1.0

    def _nav_pixel_width(self) -> int:
        base = NAV_WIDTH_COLLAPSED if self._nav_collapsed else NAV_WIDTH_EXPANDED
        return int(round(base * self._dpi_scale()))

    def _nav_colors(self) -> dict[str, str]:
        pal = self._palette
        if not self._is_dark_mode:
            style = ttk.Style(self.root)
            rail_bg = style.lookup("TFrame", "background") or pal["bg"]
            idle_fg = style.lookup("TLabel", "foreground") or pal["fg"]
        else:
            rail_bg = pal["bg"]
            idle_fg = pal["fg"]
        return {
            "rail_bg": rail_bg,
            "idle_fg": idle_fg,
            "hover_bg": pal["nav_hover"],
            "active_bg": pal["nav_active_bg"],
            "active_fg": pal["nav_active_fg"],
            "accent": pal["accent"],
        }

    def _build_navigation_rail(self) -> None:
        self._nav_palette = self._nav_colors()

        self.nav_outer = ttk.Frame(self.root, width=self._nav_pixel_width())
        self.nav_outer.grid(row=0, column=0, sticky="ns")
        self.nav_outer.grid_propagate(False)
        self.nav_outer.rowconfigure(0, weight=1)
        self.nav_outer.columnconfigure(0, weight=1)

        nav_inner = ttk.Frame(self.nav_outer, padding=(6, 12, 6, 12))
        nav_inner.grid(row=0, column=0, sticky="nsew")
        nav_inner.columnconfigure(0, weight=1)

        # Vertical divider separating nav rail from workspace
        ttk.Separator(self.nav_outer, orient=tk.VERTICAL).grid(
            row=0, column=1, sticky="ns"
        )

        self.nav_toggle_btn = ttk.Button(
            nav_inner,
            text="☰",
            style="NavToggle.TButton",
            width=3,
            command=self._toggle_navigation,
        )
        self.nav_toggle_btn.grid(
            row=0,
            column=0,
            sticky="ew" if self._nav_collapsed else "w",
            pady=(0, 12),
        )

        self._nav_buttons: dict[str, tk.Button] = {}
        self._nav_rows: dict[str, tk.Frame] = {}
        self._nav_indicators: dict[str, tk.Frame] = {}

        bar_width = max(3, int(round(4 * self._dpi_scale())))
        for idx, (key, icon, label) in enumerate(NAV_ITEMS, start=1):
            row_frame = tk.Frame(
                nav_inner,
                bg=self._nav_palette["rail_bg"],
                highlightthickness=0,
                bd=0,
            )
            row_frame.grid(row=idx, column=0, sticky="ew", pady=(0, 6))
            row_frame.columnconfigure(1, weight=1)

            indicator = tk.Frame(
                row_frame,
                width=bar_width,
                bg=self._nav_palette["rail_bg"],
                highlightthickness=0,
                bd=0,
            )
            indicator.grid(row=0, column=0, sticky="ns", pady=5)
            indicator.grid_propagate(False)

            btn = tk.Button(
                row_frame,
                text=self._format_nav_label(icon, label),
                font=self.font_body,
                anchor=tk.CENTER if self._nav_collapsed else tk.W,
                relief=tk.FLAT,
                bd=0,
                highlightthickness=0,
                padx=4 if self._nav_collapsed else 10,
                pady=8,
                cursor="hand2",
                bg=self._nav_palette["rail_bg"],
                fg=self._nav_palette["idle_fg"],
                activebackground=self._nav_palette["active_bg"],
                activeforeground=self._nav_palette["active_fg"],
                command=lambda k=key: self._switch_view(k),
            )
            btn.grid(row=0, column=1, sticky="ew")
            btn.bind("<Enter>", lambda _e, k=key: self._on_nav_hover(k, True))
            btn.bind("<Leave>", lambda _e, k=key: self._on_nav_hover(k, False))

            self._nav_rows[key] = row_frame
            self._nav_indicators[key] = indicator
            self._nav_buttons[key] = btn

        self._update_nav_visuals()

    def _on_nav_hover(self, view_key: str, entering: bool) -> None:
        if view_key == self._active_view:
            return
        bg = self._nav_palette["hover_bg"] if entering else self._nav_palette["rail_bg"]
        self._nav_rows[view_key].configure(bg=bg)
        self._nav_indicators[view_key].configure(bg=bg)
        self._nav_buttons[view_key].configure(bg=bg)

    def _apply_tree_tag_colors(self) -> None:
        pal = self._palette
        if hasattr(self, "tree") and self.tree.winfo_exists():
            self.tree.tag_configure(
                "changed", background=pal["row_changed_bg"], foreground=pal["row_changed_fg"]
            )
            self.tree.tag_configure(
                "row_even", background=pal["row_even_bg"], foreground=pal["row_fg"]
            )
            self.tree.tag_configure(
                "row_odd", background=pal["row_odd_bg"], foreground=pal["row_fg"]
            )
            self.tree.tag_configure(
                "row_even_offline", background=pal["row_even_bg"], foreground=pal["row_offline_fg"]
            )
            self.tree.tag_configure(
                "row_odd_offline", background=pal["row_odd_bg"], foreground=pal["row_offline_fg"]
            )
        if hasattr(self, "hist_tree") and self.hist_tree.winfo_exists():
            self.hist_tree.tag_configure(
                "IP_CHANGED", background=pal["hist_ip_bg"], foreground=pal["hist_ip_fg"]
            )
            self.hist_tree.tag_configure(
                "PORTS_CHANGED", background=pal["hist_ports_bg"], foreground=pal["hist_ports_fg"]
            )
            self.hist_tree.tag_configure(
                "STATUS_CHANGED", background=pal["hist_status_bg"], foreground=pal["hist_status_fg"]
            )
            self.hist_tree.tag_configure(
                "NEW_DEVICE", background=pal["hist_new_bg"], foreground=pal["hist_new_fg"]
            )
            self.hist_tree.tag_configure(
                "DHCP_CHANGED", background=pal["hist_dhcp_bg"], foreground=pal["hist_dhcp_fg"]
            )
            self.hist_tree.tag_configure(
                "DHCP_CONFLICT",
                background=pal["hist_conflict_bg"],
                foreground=pal["hist_conflict_fg"],
            )

    def _refresh_surface_cards_theme(self) -> None:
        pal = self._palette
        alive_cards: list[tk.Frame] = []
        for card in self._surface_cards:
            try:
                if card.winfo_exists():
                    card.configure(
                        bg=pal["surface"],
                        highlightbackground=pal["border"],
                        highlightcolor=pal["border"],
                    )
                    alive_cards.append(card)
            except tk.TclError:
                pass
        self._surface_cards = alive_cards
        self._update_kpi_tile_styles(force=True)

    def _on_theme_changed(self) -> None:
        if self._switching_env:
            return
        selected = (self.theme_var.get() or "System").strip()
        if selected not in THEME_MODES:
            selected = "System"
        self._apply_theme(selected, persist=True)

    def _apply_theme(self, mode: str, persist: bool = False) -> None:
        self._theme_mode = mode if mode in THEME_MODES else "System"
        self._is_dark_mode = self._resolve_dark_mode(self._theme_mode)
        self._palette = DARK_PALETTE if self._is_dark_mode else LIGHT_PALETTE

        self._configure_styles()
        self._nav_palette = self._nav_colors()
        self._update_nav_visuals()
        self._apply_tree_tag_colors()
        self._refresh_surface_cards_theme()

        if hasattr(self, "system_info_text"):
            self.system_info_text.configure(
                bg=self._palette["surface"],
                fg=self._palette["fg"],
                insertbackground=self._palette["fg"],
                selectbackground=self._palette["select_bg"],
                selectforeground=self._palette["select_fg"],
            )

        selected_dev = (
            self.db.devices.get(self._selected_mac) if self._selected_mac else None
        )
        if hasattr(self, "web_buttons_container"):
            self._render_web_buttons(selected_dev)

        if persist:
            self.db.settings.theme_mode = self._theme_mode
            self.db.save()
            resolved_label = "Dark" if self._is_dark_mode else "Light"
            self.status_var.set(
                self._t("status.theme_set", mode=self._theme_mode, resolved=resolved_label)
            )

    def _on_language_changed(self) -> None:
        if self._switching_env:
            return
        selected = normalize_language_mode(self.lang_var.get())
        self._apply_language(selected, persist=True)

    def _apply_language(self, mode: str, persist: bool = False) -> None:
        self._language_mode = normalize_language_mode(mode)
        self._lang = resolve_language_code(self._language_mode)
        self.root.title(self._t("app.title"))

        if persist:
            self.db.settings.language = self._language_mode
            self.db.save()

        # Rebuild views cleanly in the new language while preserving state & active view
        active_view = self._active_view
        saved_subnet = self.subnet_var.get() if hasattr(self, "subnet_var") else self.default_subnet
        self._switching_env = True
        try:
            self._kpi_tiles.clear()
            self._last_kpi_state = None
            self._web_buttons_state = None
            for v in list(self._views.values()):
                v.destroy()
            self._views.clear()

            self._build_devices_view()
            self._build_history_view()
            self._build_settings_view()
            self._build_about_view()
            self._refresh_surface_cards_theme()
            self._update_nav_visuals()

            if saved_subnet:
                self.subnet_var.set(saved_subnet)
            self._refresh_device_table()
            self._refresh_history_table()
            if self._selected_mac and self._selected_mac in self.db.devices:
                dev = self.db.devices[self._selected_mac]
                self._populate_form(dev)
                self._render_web_buttons(dev, force=True)

            if hasattr(self, "cancel_scan_btn"):
                self.cancel_scan_btn.configure(text=self._t("status.cancel"))
            self._switch_view(active_view)
        finally:
            self._switching_env = False

        if persist:
            self.status_var.set(self._t("status.lang_set", mode=self._language_mode))

    def _update_nav_visuals(self) -> None:
        pal = self._nav_palette
        for key, icon, label in NAV_ITEMS:
            is_active = key == self._active_view
            row_bg = pal["active_bg"] if is_active else pal["rail_bg"]
            ind_bg = pal["accent"] if is_active else pal["rail_bg"]
            fg = pal["active_fg"] if is_active else pal["idle_fg"]
            font = self.font_body_bold if is_active else self.font_body

            self._nav_rows[key].configure(bg=row_bg)
            self._nav_indicators[key].configure(bg=ind_bg)
            self._nav_buttons[key].configure(
                text=self._format_nav_label(icon, label, key),
                font=font,
                anchor=tk.CENTER if self._nav_collapsed else tk.W,
                padx=4 if self._nav_collapsed else 10,
                bg=row_bg,
                fg=fg,
                activebackground=pal["active_bg"],
                activeforeground=pal["active_fg"],
            )

    def _format_nav_label(self, icon: str, label: str, key: str = "") -> str:
        translated = self._t(f"nav.{key}") if key else label
        return icon if self._nav_collapsed else f"{icon}  {translated}"

    def _toggle_navigation(self) -> None:
        self._nav_collapsed = not self._nav_collapsed
        self.nav_outer.configure(width=self._nav_pixel_width())
        self.nav_toggle_btn.grid_configure(
            sticky="ew" if self._nav_collapsed else "w"
        )
        self._update_nav_visuals()
        self.db.settings.nav_collapsed = self._nav_collapsed
        self.db.save()

    def _switch_view(self, view_key: str) -> None:
        if view_key not in self._views:
            return
        self._active_view = view_key
        self._views[view_key].tkraise()
        self._update_nav_visuals()

    # ------------------------------------------------------------------
    # View 1: Devices (Table + Inspector + Quick Web Access)
    # ------------------------------------------------------------------

    def _build_devices_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.rowconfigure(3, weight=1)
        view.columnconfigure(0, weight=1)
        self._views["devices"] = view

        # Row 0: Clean Page Header (Title left, Subnet + Actions right-aligned)
        header = ttk.Frame(view)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)

        title_wrap = ttk.Frame(header)
        title_wrap.grid(row=0, column=0, sticky="w")
        ttk.Label(title_wrap, text=self._t("devices.title"), style="PageTitle.TLabel").pack(
            side=tk.LEFT
        )
        self.temp_mode_badge = ttk.Label(
            title_wrap,
            text=self._t("devices.temp_badge"),
            style="Warning.TLabel",
        )
        if self.db.temporary:
            self.temp_mode_badge.pack(side=tk.LEFT, padx=(12, 0))

        actions = ttk.Frame(header)
        actions.grid(row=0, column=1, sticky="e")

        ttk.Label(actions, text=self._t("devices.subnet")).pack(side=tk.LEFT, padx=(0, 6))
        self.subnet_var = tk.StringVar(value=self.default_subnet)
        self.subnet_var.trace_add("write", lambda *_: self._clear_subnet_error())
        self.subnet_entry = ttk.Combobox(
            actions,
            textvariable=self.subnet_var,
            values=[self.default_subnet] if self.default_subnet else [],
            width=19,
            font=self.font_mono,
        )
        self.subnet_entry.pack(side=tk.LEFT, padx=(0, 12))
        self.subnet_entry.bind("<Return>", lambda _e: self.start_network_scan())
        self.subnet_entry.bind("<<ComboboxSelected>>", lambda _e: self._clear_subnet_error())

        ttk.Button(
            actions,
            text=self._t("devices.new_device"),
            style="Secondary.TButton",
            command=self._prepare_new_device_form,
        ).pack(side=tk.LEFT, padx=(0, 8))

        # Single Primary Action for the Devices view
        self.scan_btn = ttk.Button(
            actions,
            text=self._t("devices.scan_network"),
            width=16,
            style="Primary.TButton",
            command=self.start_network_scan,
        )
        self.scan_btn.pack(side=tk.LEFT)

        # Inline subnet validation error (only visible when non-empty)
        self.subnet_error_var = tk.StringVar(value="")
        self.subnet_error_label = ttk.Label(
            header, textvariable=self.subnet_error_var, style="Error.TLabel"
        )

        # Row 1: Compact Clickable KPI Stat Cards + Clear Alerts
        overview_bar = ttk.Frame(view)
        overview_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        overview_bar.columnconfigure(0, weight=1)

        kpi_strip = ttk.Frame(overview_bar)
        kpi_strip.grid(row=0, column=0, sticky="w")

        self.summary_var = tk.StringVar(value="")
        self._build_kpi_tile(kpi_strip, "online", self._t("kpi.online"), clickable=True)
        self._build_kpi_tile(kpi_strip, "saved", self._t("kpi.saved"), clickable=True)
        self._build_kpi_tile(kpi_strip, "offline", self._t("kpi.offline"), clickable=False)
        self._build_kpi_tile(kpi_strip, "alerts", self._t("kpi.alerts"), clickable=True)
        self._build_kpi_tile(kpi_strip, "dhcp", self._t("kpi.dhcp"), clickable=False, min_width=138)

        ttk.Button(
            overview_bar,
            text=self._t("devices.clear_alerts"),
            style="Secondary.TButton",
            command=self._acknowledge_all,
        ).grid(row=0, column=1, sticky="e")

        # Row 2: Filter & Table Controls Bar
        filter_bar = ttk.Frame(view)
        filter_bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        ttk.Label(filter_bar, text=self._t("devices.filter")).pack(side=tk.LEFT, padx=(0, 8))
        self.search_var = tk.StringVar(value=self.db.settings.search_query)
        self.search_var.trace_add("write", lambda *_: self._on_filter_changed())
        self.search_entry = ttk.Entry(filter_bar, textvariable=self.search_var, width=24)
        self.search_entry.pack(side=tk.LEFT, padx=(0, 12))

        self.filter_saved_var = tk.BooleanVar(value=self.db.settings.filter_saved_only)
        ttk.Checkbutton(
            filter_bar,
            text=self._t("devices.filter_saved"),
            variable=self.filter_saved_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.filter_online_var = tk.BooleanVar(value=self.db.settings.filter_online_only)
        ttk.Checkbutton(
            filter_bar,
            text=self._t("devices.filter_online"),
            variable=self.filter_online_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.filter_changed_var = tk.BooleanVar(
            value=self.db.settings.filter_changed_only
        )
        ttk.Checkbutton(
            filter_bar,
            text=self._t("devices.filter_alerts"),
            variable=self.filter_changed_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 12))

        self.columns_menubutton = ttk.Menubutton(
            filter_bar,
            text=self._t("devices.columns"),
        )
        self.columns_menu = tk.Menu(self.columns_menubutton, tearoff=0)
        self.columns_menubutton.configure(menu=self.columns_menu)
        self.columns_menubutton.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            filter_bar,
            text=self._t("devices.copy_row"),
            style="Secondary.TButton",
            command=self._copy_selected_device_row,
        ).pack(side=tk.LEFT)

        self._column_vars: dict[str, tk.BooleanVar] = {}
        hidden_set = set(self.db.settings.hidden_columns)
        # Ensure at least one column is visible even if settings were edited manually
        if len(hidden_set) >= len(DEVICE_TABLE_COLUMNS):
            hidden_set.clear()
        for col, label, _width in self._device_columns_meta():
            var = tk.BooleanVar(value=(col not in hidden_set))
            self._column_vars[col] = var
            self.columns_menu.add_checkbutton(
                label=label,
                variable=var,
                command=lambda c=col: self._toggle_column_visibility(c),
            )
        self.columns_menu.add_separator()
        self.columns_menu.add_command(
            label=self._t("devices.show_all_columns"),
            command=self._show_all_columns,
        )

        # Row 3: Horizontal PanedWindow (Device Table + Inspector)
        paned = ttk.PanedWindow(view, orient=tk.HORIZONTAL)
        paned.grid(row=3, column=0, sticky="nsew")

        # Left Pane: Device Table
        table_container = ttk.Frame(paned)
        paned.add(table_container, weight=3)

        columns = tuple(col for col, _, _ in DEVICE_TABLE_COLUMNS)
        self.tree = ttk.Treeview(
            table_container,
            columns=columns,
            show="headings",
            selectmode="browse",
        )

        for col, label, width in self._device_columns_meta():
            self.tree.heading(
                col,
                text=label,
                command=lambda c=col: self._sort_by_column(c),
            )
            self.tree.column(col, width=width, minwidth=65, anchor=tk.W)
        self._apply_visible_columns()
        self._apply_tree_tag_colors()

        tree_scroll_y = ttk.Scrollbar(
            table_container, orient=tk.VERTICAL, command=self.tree.yview
        )
        tree_scroll_x = ttk.Scrollbar(
            table_container, orient=tk.HORIZONTAL, command=self.tree.xview
        )
        self.tree.configure(
            yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set
        )

        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll_y.grid(row=0, column=1, sticky="ns")
        tree_scroll_x.grid(row=1, column=0, sticky="ew")
        table_container.rowconfigure(0, weight=1)
        table_container.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<Button-3>", self._on_tree_right_click)
        self.tree.bind("<Control-c>", lambda _e: self._copy_selected_device_row())
        self.tree.bind("<Control-C>", lambda _e: self._copy_selected_device_row())

        # Right Pane: Selected Device Inspector & Quick Web Access (Elevated Surface Cards)
        inspector_frame = ttk.Frame(paned, padding=(12, 0, 0, 0))
        paned.add(inspector_frame, weight=1)

        editor_outer, editor_inner = self._create_surface_card(
            inspector_frame, title=self._t("inspector.title"), padding=10
        )
        editor_outer.pack(fill=tk.X, pady=(0, 8))

        editor_card = ttk.Frame(editor_inner, style="CardBody.TFrame")
        editor_card.pack(fill=tk.X)
        editor_card.columnconfigure(1, weight=1)

        # Device Name + collapsible inline validation
        ttk.Label(editor_card, text=self._t("inspector.name"), style="Card.TLabel").grid(
            row=0, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_name_var = tk.StringVar()
        self.edit_name_var.trace_add("write", lambda *_: self._clear_field_error("name"))
        self.name_entry = ttk.Entry(editor_card, textvariable=self.edit_name_var)
        self.name_entry.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0, 4))
        self.name_entry.bind("<Return>", lambda _e: self._save_device_from_form())
        self.name_error_var = tk.StringVar(value="")
        self.name_error_label = ttk.Label(
            editor_card, textvariable=self.name_error_var, style="CardError.TLabel"
        )

        # MAC Address (monospace) + collapsible inline validation
        ttk.Label(editor_card, text=self._t("inspector.mac"), style="Card.TLabel").grid(
            row=2, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_mac_var = tk.StringVar()
        self.edit_mac_var.trace_add("write", lambda *_: self._clear_field_error("mac"))
        self.mac_entry = ttk.Entry(
            editor_card, textvariable=self.edit_mac_var, style="Mono.TEntry"
        )
        self.mac_entry.grid(row=2, column=1, sticky="ew", pady=(0, 4))
        ttk.Button(
            editor_card,
            text=self._t("inspector.copy"),
            width=8,
            command=lambda: self._copy_to_clipboard(self.edit_mac_var.get()),
        ).grid(row=2, column=2, padx=(8, 0), pady=(0, 4))
        self.mac_error_var = tk.StringVar(value="")
        self.mac_error_label = ttk.Label(
            editor_card, textvariable=self.mac_error_var, style="CardError.TLabel"
        )

        # Manufacturer
        ttk.Label(editor_card, text=self._t("inspector.vendor"), style="Card.TLabel").grid(
            row=4, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_vendor_var = tk.StringVar(value="—")
        ttk.Label(editor_card, textvariable=self.edit_vendor_var, style="Card.TLabel").grid(
            row=4, column=1, columnspan=2, sticky=tk.W, pady=(0, 4)
        )

        # IP Address (monospace) + collapsible inline validation
        ttk.Label(editor_card, text=self._t("inspector.ip"), style="Card.TLabel").grid(
            row=5, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_ip_var = tk.StringVar()
        self.edit_ip_var.trace_add("write", lambda *_: self._clear_field_error("ip"))
        self.ip_entry = ttk.Entry(
            editor_card, textvariable=self.edit_ip_var, style="Mono.TEntry"
        )
        self.ip_entry.grid(row=5, column=1, sticky="ew", pady=(0, 4))
        ttk.Button(
            editor_card,
            text=self._t("inspector.copy"),
            width=8,
            command=lambda: self._copy_to_clipboard(self.edit_ip_var.get()),
        ).grid(row=5, column=2, padx=(8, 0), pady=(0, 4))
        self.ip_error_var = tk.StringVar(value="")
        self.ip_error_label = ttk.Label(
            editor_card, textvariable=self.ip_error_var, style="CardError.TLabel"
        )

        # Hostname
        ttk.Label(editor_card, text=self._t("inspector.hostname"), style="Card.TLabel").grid(
            row=7, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_hostname_var = tk.StringVar(value="—")
        ttk.Label(
            editor_card, textvariable=self.edit_hostname_var, style="CardMono.TLabel"
        ).grid(row=7, column=1, columnspan=2, sticky=tk.W, pady=(0, 4))

        # DHCP Server
        ttk.Label(editor_card, text=self._t("inspector.dhcp"), style="Card.TLabel").grid(
            row=8, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_dhcp_var = tk.StringVar(value=self._t("inspector.dhcp_no"))
        self.edit_dhcp_label = ttk.Label(
            editor_card, textvariable=self.edit_dhcp_var, style="Card.TLabel"
        )
        self.edit_dhcp_label.grid(row=8, column=1, columnspan=2, sticky=tk.W, pady=(0, 4))

        # Location (fixed placement, e.g. Living Room, Server Rack)
        ttk.Label(editor_card, text=self._t("inspector.location"), style="Card.TLabel").grid(
            row=9, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_location_var = tk.StringVar()
        self.location_entry = ttk.Entry(editor_card, textvariable=self.edit_location_var)
        self.location_entry.grid(
            row=9, column=1, columnspan=2, sticky="ew", pady=(0, 4)
        )

        # Notes
        ttk.Label(editor_card, text=self._t("inspector.notes"), style="Card.TLabel").grid(
            row=10, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_notes_var = tk.StringVar()
        ttk.Entry(editor_card, textvariable=self.edit_notes_var).grid(
            row=10, column=1, columnspan=2, sticky="ew", pady=(0, 4)
        )

        # Cross-environment sightings (first / last seen per environment)
        ttk.Label(editor_card, text=self._t("inspector.seen_in"), style="Card.TLabel").grid(
            row=11, column=0, sticky=tk.NW, pady=(0, 6), padx=(0, 8)
        )
        self.edit_seen_in_var = tk.StringVar(value="—")
        ttk.Label(
            editor_card,
            textvariable=self.edit_seen_in_var,
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        ).grid(row=11, column=1, columnspan=2, sticky=tk.W, pady=(0, 6))

        flags_row = ttk.Frame(editor_card, style="CardBody.TFrame")
        flags_row.grid(row=12, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        self.edit_saved_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            flags_row,
            text=self._t("inspector.monitor_db"),
            variable=self.edit_saved_var,
            style="Card.TCheckbutton",
        ).pack(side=tk.LEFT, padx=(0, 14))
        self.edit_mobile_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            flags_row,
            text=self._t("inspector.mobile"),
            variable=self.edit_mobile_var,
            style="Card.TCheckbutton",
            command=self._sync_location_entry_state,
        ).pack(side=tk.LEFT)

        # Secondary actions (primary action on this view is Scan Network)
        btn_row1 = ttk.Frame(editor_card, style="CardBody.TFrame")
        btn_row1.grid(row=13, column=0, columnspan=3, sticky="ew", pady=(0, 4))
        btn_row1.columnconfigure(0, weight=1)
        btn_row1.columnconfigure(1, weight=1)

        ttk.Button(
            btn_row1,
            text=self._t("inspector.save"),
            style="Secondary.TButton",
            command=self._save_device_from_form,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.rescan_btn = ttk.Button(
            btn_row1,
            text=self._t("inspector.rescan"),
            width=13,
            style="Secondary.TButton",
            command=self._rescan_selected_device,
        )
        self.rescan_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        btn_row2 = ttk.Frame(editor_card, style="CardBody.TFrame")
        btn_row2.grid(row=14, column=0, columnspan=3, sticky="ew", pady=(0, 2))
        btn_row2.columnconfigure(0, weight=1)
        btn_row2.columnconfigure(1, weight=1)

        ttk.Button(
            btn_row2,
            text=self._t("inspector.clear_alert"),
            style="Secondary.TButton",
            command=self._acknowledge_selected,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ttk.Button(
            btn_row2,
            text=self._t("inspector.delete"),
            style="Secondary.TButton",
            command=self._delete_selected_device,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Web-Management Quick Access Card (Elevated Surface Card)
        web_outer, self.web_card = self._create_surface_card(
            inspector_frame, title=self._t("web.title"), padding=10
        )
        web_outer.pack(fill=tk.BOTH, expand=True)

        self.web_buttons_container = ttk.Frame(self.web_card, style="CardBody.TFrame")
        self.web_buttons_container.pack(fill=tk.BOTH, expand=True)
        self._render_web_buttons(None)

    def _build_kpi_tile(
        self,
        parent: tk.Widget,
        key: str,
        label: str,
        clickable: bool = False,
        min_width: int = 92,
    ) -> None:
        pal = self._palette
        outer = tk.Frame(
            parent,
            bg=pal["surface"],
            highlightthickness=1,
            highlightbackground=pal["border"],
            highlightcolor=pal["border"],
            bd=0,
            cursor="hand2" if clickable else "",
        )
        outer.pack(side=tk.LEFT, padx=(0, 8))
        self._surface_cards.append(outer)

        inner = tk.Frame(outer, bg=pal["surface"], padx=12, pady=6)
        inner.pack(fill=tk.BOTH, expand=True)
        inner.configure(width=min_width)

        val_var = tk.StringVar(value="0")
        val_lbl = tk.Label(
            inner,
            textvariable=val_var,
            font=self.font_kpi_value,
            bg=pal["surface"],
            fg=pal["fg"],
            anchor=tk.W,
            cursor="hand2" if clickable else "",
        )
        val_lbl.pack(anchor=tk.W)

        cap_lbl = tk.Label(
            inner,
            text=label,
            font=self.font_small,
            bg=pal["surface"],
            fg=pal["fg_muted"],
            anchor=tk.W,
            cursor="hand2" if clickable else "",
        )
        cap_lbl.pack(anchor=tk.W)

        if clickable:
            for w in (outer, inner, val_lbl, cap_lbl):
                w.bind("<Button-1>", lambda _e, k=key: self._on_kpi_tile_click(k))

        self._kpi_tiles[key] = {
            "outer": outer,
            "inner": inner,
            "val_var": val_var,
            "val_lbl": val_lbl,
            "cap_lbl": cap_lbl,
            "clickable": clickable,
        }

    def _on_kpi_tile_click(self, key: str) -> None:
        if key == "online":
            self.filter_online_var.set(not self.filter_online_var.get())
            self._on_filter_changed()
        elif key == "saved":
            self.filter_saved_var.set(not self.filter_saved_var.get())
            self._on_filter_changed()
        elif key == "alerts":
            self.filter_changed_var.set(not self.filter_changed_var.get())
            self._on_filter_changed()

    def _update_kpi_tile_styles(self, force: bool = False) -> None:
        if not self._kpi_tiles:
            return
        pal = self._palette
        active_map = {
            "online": bool(hasattr(self, "filter_online_var") and self.filter_online_var.get()),
            "saved": bool(hasattr(self, "filter_saved_var") and self.filter_saved_var.get()),
            "alerts": bool(hasattr(self, "filter_changed_var") and self.filter_changed_var.get()),
        }
        kpi_state = (
            self._is_dark_mode,
            active_map["online"],
            active_map["saved"],
            active_map["alerts"],
            tuple(str(self._kpi_tiles[k]["val_var"].get()) for k in self._kpi_tiles),  # type: ignore[union-attr]
        )
        if not force and kpi_state == self._last_kpi_state:
            return
        self._last_kpi_state = kpi_state

        for key, meta in self._kpi_tiles.items():
            is_active = active_map.get(key, False)
            bg = pal["nav_active_bg"] if is_active else pal["surface"]
            border = pal["accent"] if is_active else pal["border"]
            fg = pal["nav_active_fg"] if is_active else pal["fg"]
            if key == "alerts" and not is_active:
                val_text = str(meta["val_var"].get())  # type: ignore[union-attr]
                if val_text.isdigit() and int(val_text) > 0:
                    fg = pal["warning"]
            elif key == "online" and not is_active:
                fg = pal["success"]

            outer = meta["outer"]
            inner = meta["inner"]
            val_lbl = meta["val_lbl"]
            cap_lbl = meta["cap_lbl"]
            cap_fg = pal["nav_active_fg"] if is_active else pal["fg_muted"]

            if (
                outer.cget("bg") != bg  # type: ignore[union-attr]
                or outer.cget("highlightbackground") != border  # type: ignore[union-attr]
            ):
                outer.configure(  # type: ignore[union-attr]
                    bg=bg, highlightbackground=border, highlightcolor=border
                )
            if inner.cget("bg") != bg:  # type: ignore[union-attr]
                inner.configure(bg=bg)  # type: ignore[union-attr]
            if val_lbl.cget("bg") != bg or val_lbl.cget("fg") != fg:  # type: ignore[union-attr]
                val_lbl.configure(bg=bg, fg=fg)  # type: ignore[union-attr]
            if cap_lbl.cget("bg") != bg or cap_lbl.cget("fg") != cap_fg:  # type: ignore[union-attr]
                cap_lbl.configure(bg=bg, fg=cap_fg)  # type: ignore[union-attr]

    # ------------------------------------------------------------------
    # View 2: Parameter Change History & Alerts Log
    # ------------------------------------------------------------------

    def _build_history_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.rowconfigure(2, weight=1)
        view.columnconfigure(0, weight=1)
        self._views["history"] = view

        header = ttk.Frame(view)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(
            header, text=self._t("history.title"), style="PageTitle.TLabel"
        ).pack(side=tk.LEFT)

        ttk.Button(
            header,
            text=self._t("history.clear"),
            style="Secondary.TButton",
            command=self._clear_history,
        ).pack(side=tk.RIGHT)
        ttk.Button(
            header,
            text=self._t("history.ack_all"),
            style="Primary.TButton",
            command=self._acknowledge_all,
        ).pack(side=tk.RIGHT, padx=(0, 8))

        # Row 1: History Filter, Type Dropdown, Columns Menu & Count
        hist_filter_bar = ttk.Frame(view)
        hist_filter_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        ttk.Label(hist_filter_bar, text=self._t("devices.filter")).pack(side=tk.LEFT, padx=(0, 8))
        self.hist_search_var = tk.StringVar(value=self.db.settings.history_search_query)
        self.hist_search_var.trace_add("write", lambda *_: self._on_history_filter_changed())
        self.hist_search_entry = ttk.Entry(
            hist_filter_bar, textvariable=self.hist_search_var, width=24
        )
        self.hist_search_entry.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(hist_filter_bar, text=self._t("history.type")).pack(side=tk.LEFT, padx=(0, 8))
        initial_type = self.db.settings.history_type_filter or "ALL"
        self.hist_type_var = tk.StringVar(value=initial_type)
        hist_type_cb = ttk.Combobox(
            hist_filter_bar,
            textvariable=self.hist_type_var,
            values=list(HISTORY_TYPE_FILTERS),
            width=16,
            state="readonly",
        )
        hist_type_cb.pack(side=tk.LEFT, padx=(0, 12))
        hist_type_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_history_filter_changed())

        self.hist_columns_menubutton = ttk.Menubutton(
            hist_filter_bar,
            text=self._t("devices.columns"),
        )
        self.hist_columns_menu = tk.Menu(self.hist_columns_menubutton, tearoff=0)
        self.hist_columns_menubutton.configure(menu=self.hist_columns_menu)
        self.hist_columns_menubutton.pack(side=tk.LEFT, padx=(0, 8))

        self._hist_column_vars: dict[str, tk.BooleanVar] = {}
        hist_hidden_set = set(self.db.settings.history_hidden_columns)
        if len(hist_hidden_set) >= len(HISTORY_TABLE_COLUMNS):
            hist_hidden_set.clear()
        for col, label, _width in self._history_columns_meta():
            var = tk.BooleanVar(value=(col not in hist_hidden_set))
            self._hist_column_vars[col] = var
            self.hist_columns_menu.add_checkbutton(
                label=label,
                variable=var,
                command=lambda c=col: self._toggle_history_column_visibility(c),
            )
        self.hist_columns_menu.add_separator()
        self.hist_columns_menu.add_command(
            label=self._t("devices.show_all_columns"),
            command=self._show_all_history_columns,
        )

        ttk.Button(
            hist_filter_bar,
            text=self._t("devices.copy_row"),
            style="Secondary.TButton",
            command=self._copy_selected_history_row,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.hist_summary_var = tk.StringVar(value="")
        ttk.Label(
            hist_filter_bar, textvariable=self.hist_summary_var, style="Summary.TLabel"
        ).pack(side=tk.RIGHT)

        # Row 2: History Table
        table_frame = ttk.Frame(view)
        table_frame.grid(row=2, column=0, sticky="nsew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        hist_cols = tuple(col for col, _, _ in HISTORY_TABLE_COLUMNS)
        self.hist_tree = ttk.Treeview(
            table_frame,
            columns=hist_cols,
            show="headings",
            style="Mono.Treeview",
        )
        for col, label, width in self._history_columns_meta():
            self.hist_tree.heading(
                col,
                text=label,
                command=lambda c=col: self._sort_history_by_column(c),
            )
            self.hist_tree.column(col, width=width, minwidth=70, anchor=tk.W)
        self._update_history_headings()
        self._apply_visible_history_columns()
        self._apply_tree_tag_colors()

        hist_scroll_y = ttk.Scrollbar(
            table_frame, orient=tk.VERTICAL, command=self.hist_tree.yview
        )
        hist_scroll_x = ttk.Scrollbar(
            table_frame, orient=tk.HORIZONTAL, command=self.hist_tree.xview
        )
        self.hist_tree.configure(
            yscrollcommand=hist_scroll_y.set, xscrollcommand=hist_scroll_x.set
        )
        self.hist_tree.grid(row=0, column=0, sticky="nsew")
        hist_scroll_y.grid(row=0, column=1, sticky="ns")
        hist_scroll_x.grid(row=1, column=0, sticky="ew")
        self.hist_tree.bind("<Button-3>", self._on_hist_tree_right_click)
        self.hist_tree.bind("<Control-c>", lambda _e: self._copy_selected_history_row())
        self.hist_tree.bind("<Control-C>", lambda _e: self._copy_selected_history_row())

    # ------------------------------------------------------------------
    # View 3: Settings (Scan, Ports, Auto-Scan, Notifications, Import/Export)
    # ------------------------------------------------------------------

    def _build_settings_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.columnconfigure(0, weight=1)
        self._views["settings"] = view

        ttk.Label(view, text=self._t("settings.title"), style="PageTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 14)
        )

        # Comfortable Win11 Settings column container
        stack = ttk.Frame(view)
        stack.grid(row=1, column=0, sticky="nw")

        # Card 1: Active Network Environment (Profile management & cleanup)
        self._settings_env_card_var = tk.StringVar(
            value=self._t("settings.card_env", env=self._active_environment)
        )
        env_outer, env_card = self._create_surface_card(
            stack, title_var=self._settings_env_card_var, padding=16
        )
        env_outer.pack(fill=tk.X, pady=(0, 12))

        env_row = ttk.Frame(env_card, style="CardBody.TFrame")
        env_row.pack(fill=tk.X, pady=(0, 10))
        env_meta = ttk.Frame(env_row, style="CardBody.TFrame")
        env_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(env_meta, text=self._t("settings.env_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        env_desc = self._t("settings.env_desc")
        if os.environ.get("DEVICE_MONITOR_ENV", "").strip():
            env_desc += self._t("settings.env_override_note")
        ttk.Label(env_meta, text=env_desc, style="CardMuted.TLabel").pack(anchor=tk.W)

        env_controls = ttk.Frame(env_row, style="CardBody.TFrame")
        env_controls.pack(side=tk.RIGHT)

        self.env_var = tk.StringVar(value=self._active_environment)
        self.env_combo = ttk.Combobox(
            env_controls,
            textvariable=self.env_var,
            values=list_environment_names(self._env_base_dir, include_temporary=True),
            width=14,
            state="readonly",
        )
        self.env_combo.pack(side=tk.LEFT, padx=(0, 6))
        self.env_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_environment_changed())

        ttk.Button(
            env_controls,
            text=self._t("settings.env_add"),
            style="Secondary.TButton",
            command=self._add_environment_dialog,
        ).pack(side=tk.LEFT, padx=(0, 4))

        self.env_rename_btn = ttk.Button(
            env_controls,
            text=self._t("settings.env_rename"),
            style="Secondary.TButton",
            command=self._rename_environment_dialog,
        )
        self.env_rename_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.env_delete_btn = ttk.Button(
            env_controls,
            text=self._t("settings.env_delete"),
            style="Secondary.TButton",
            command=self._delete_environment_dialog,
        )
        self.env_delete_btn.pack(side=tk.LEFT)

        ttk.Separator(env_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        prune_row = ttk.Frame(env_card, style="CardBody.TFrame")
        prune_row.pack(fill=tk.X, pady=(0, 10))
        prune_meta = ttk.Frame(prune_row, style="CardBody.TFrame")
        prune_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(prune_meta, text=self._t("settings.prune_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            prune_meta,
            text=self._t("settings.prune_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)
        ttk.Button(
            prune_row,
            text=self._t("settings.prune_btn"),
            style="Secondary.TButton",
            command=self._prune_offline_unsaved_devices,
        ).pack(side=tk.RIGHT)

        ttk.Separator(env_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        cleanup_row = ttk.Frame(env_card, style="CardBody.TFrame")
        cleanup_row.pack(fill=tk.X)
        cleanup_meta = ttk.Frame(cleanup_row, style="CardBody.TFrame")
        cleanup_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(cleanup_meta, text=self._t("settings.cleanup_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            cleanup_meta,
            text=self._t("settings.cleanup_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)
        ttk.Button(
            cleanup_row,
            text=self._t("settings.cleanup_btn"),
            style="Secondary.TButton",
            command=self._cleanup_current_environment,
        ).pack(side=tk.RIGHT)

        # Card 2: Environment-Specific Settings (Ports, Auto-Scan, Notifications, Import/Export)
        self._settings_env_settings_card_var = tk.StringVar(
            value=self._t("settings.card_env_settings", env=self._active_environment)
        )
        scan_outer, scan_card = self._create_surface_card(
            stack, title_var=self._settings_env_settings_card_var, padding=16
        )
        scan_outer.pack(fill=tk.X, pady=(0, 12))

        ports_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        ports_row.pack(fill=tk.X, pady=(0, 4))
        ports_row.columnconfigure(1, weight=1)

        ports_meta = ttk.Frame(ports_row, style="CardBody.TFrame")
        ports_meta.grid(row=0, column=0, sticky="w", padx=(0, 16))
        ttk.Label(ports_meta, text=self._t("settings.ports_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            ports_meta,
            text=self._t("settings.ports_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        self.ports_var = tk.StringVar(
            value=", ".join(map(str, self.db.settings.ports))
        )
        self.ports_var.trace_add("write", lambda *_: self.ports_error_var.set(""))
        ttk.Entry(
            ports_row, textvariable=self.ports_var, style="Mono.TEntry", width=36
        ).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(
            ports_row,
            text=self._t("settings.apply_ports"),
            style="Primary.TButton",
            command=self._apply_ports_from_settings,
        ).grid(row=0, column=2)

        self.ports_error_var = tk.StringVar(value="")
        ttk.Label(
            scan_card, textvariable=self.ports_error_var, style="CardError.TLabel"
        ).pack(anchor=tk.W, pady=(0, 8))

        ttk.Separator(scan_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(2, 10))

        auto_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        auto_row.pack(fill=tk.X, pady=(0, 10))
        auto_meta = ttk.Frame(auto_row, style="CardBody.TFrame")
        auto_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(auto_meta, text=self._t("settings.autoscan_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            auto_meta,
            text=self._t("settings.autoscan_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        auto_ctrl = ttk.Frame(auto_row, style="CardBody.TFrame")
        auto_ctrl.pack(side=tk.RIGHT)
        self.auto_scan_var = tk.BooleanVar(value=self.db.settings.auto_scan_enabled)
        ttk.Checkbutton(
            auto_ctrl,
            text=self._t("settings.autoscan_every"),
            variable=self.auto_scan_var,
            style="Card.TCheckbutton",
            command=self._on_settings_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.interval_var = tk.StringVar(
            value=self._sec_to_interval_label(self.db.settings.scan_interval_sec)
        )
        interval_cb = ttk.Combobox(
            auto_ctrl,
            textvariable=self.interval_var,
            values=list(INTERVAL_OPTIONS.keys()),
            width=10,
            state="readonly",
        )
        interval_cb.pack(side=tk.LEFT)
        interval_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_settings_changed())

        ttk.Separator(scan_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        io_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        io_row.pack(fill=tk.X)
        io_meta = ttk.Frame(io_row, style="CardBody.TFrame")
        io_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(io_meta, text=self._t("settings.io_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            io_meta,
            text=self._t("settings.io_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        io_btns = ttk.Frame(io_row, style="CardBody.TFrame")
        io_btns.pack(side=tk.RIGHT)
        ttk.Button(
            io_btns,
            text=self._t("settings.export"),
            style="Secondary.TButton",
            command=self._export_devices_dialog,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            io_btns,
            text=self._t("settings.import"),
            style="Secondary.TButton",
            command=self._import_devices_dialog,
        ).pack(side=tk.LEFT)

        # Card 3: Global App Settings (Theme, Language & Notifications — shared across all environments)
        global_outer, global_card = self._create_surface_card(
            stack, title=self._t("settings.card_global"), padding=16
        )
        global_outer.pack(fill=tk.X)

        theme_row = ttk.Frame(global_card, style="CardBody.TFrame")
        theme_row.pack(fill=tk.X, pady=(0, 10))
        theme_meta = ttk.Frame(theme_row, style="CardBody.TFrame")
        theme_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(theme_meta, text=self._t("settings.theme_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            theme_meta,
            text=self._t("settings.theme_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        self.theme_var = tk.StringVar(value=self._theme_mode)
        theme_cb = ttk.Combobox(
            theme_row,
            textvariable=self.theme_var,
            values=list(THEME_MODES),
            width=12,
            state="readonly",
        )
        theme_cb.pack(side=tk.RIGHT)
        theme_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_theme_changed())

        ttk.Separator(global_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        lang_row = ttk.Frame(global_card, style="CardBody.TFrame")
        lang_row.pack(fill=tk.X, pady=(0, 10))
        lang_meta = ttk.Frame(lang_row, style="CardBody.TFrame")
        lang_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(lang_meta, text=self._t("settings.lang_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            lang_meta,
            text=self._t("settings.lang_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        self.lang_var = tk.StringVar(value=self._language_mode)
        lang_cb = ttk.Combobox(
            lang_row,
            textvariable=self.lang_var,
            values=list(LANGUAGE_MODES),
            width=12,
            state="readonly",
        )
        lang_cb.pack(side=tk.RIGHT)
        lang_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_language_changed())

        ttk.Separator(global_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        notif_row = ttk.Frame(global_card, style="CardBody.TFrame")
        notif_row.pack(fill=tk.X)
        notif_meta = ttk.Frame(notif_row, style="CardBody.TFrame")
        notif_meta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))
        ttk.Label(notif_meta, text=self._t("settings.toast_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ttk.Label(
            notif_meta,
            text=self._t("settings.toast_desc"),
            style="CardMuted.TLabel",
        ).pack(anchor=tk.W)

        notif_ctrl = ttk.Frame(notif_row, style="CardBody.TFrame")
        notif_ctrl.pack(side=tk.RIGHT)
        self.toast_var = tk.BooleanVar(value=self.db.settings.toast_notifications)
        ttk.Checkbutton(
            notif_ctrl,
            text=self._t("settings.enabled"),
            variable=self.toast_var,
            style="Card.TCheckbutton",
            command=self._on_settings_changed,
        ).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(
            notif_ctrl,
            text=self._t("settings.test_alert"),
            style="Secondary.TButton",
            command=self._test_toast,
        ).pack(side=tk.LEFT)

        self._sync_environment_controls()

    # ------------------------------------------------------------------
    # View 4: About & System Info (Traceability)
    # ------------------------------------------------------------------

    def _build_about_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.columnconfigure(0, weight=1)
        self._views["about"] = view

        header = ttk.Frame(view)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ttk.Label(
            header, text=self._t("about.title"), style="PageTitle.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            header,
            text=f"v{self.build_info.version}",
            style="VersionPill.TLabel",
        ).pack(side=tk.LEFT, padx=(10, 0))

        info_outer, info_card = self._create_surface_card(
            view, title=self._t("about.card"), padding=16
        )
        info_outer.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        text_wrap = ttk.Frame(info_card, style="CardBody.TFrame")
        text_wrap.pack(fill=tk.X, pady=(0, 12))
        text_wrap.columnconfigure(0, weight=1)

        self.system_info_text = tk.Text(
            text_wrap,
            height=10,
            font=self.font_mono,
            wrap=tk.NONE,
            relief=tk.FLAT,
            borderwidth=0,
            bg=self._palette["surface"],
            fg=self._palette["fg"],
            insertbackground=self._palette["fg"],
            selectbackground=self._palette["select_bg"],
            selectforeground=self._palette["select_fg"],
        )
        info_scroll_x = ttk.Scrollbar(
            text_wrap, orient=tk.HORIZONTAL, command=self.system_info_text.xview
        )
        self.system_info_text.configure(xscrollcommand=info_scroll_x.set)
        self.system_info_text.insert("1.0", self.build_info.format_system_info())
        self.system_info_text.configure(state=tk.DISABLED)
        self.system_info_text.grid(row=0, column=0, sticky="ew")
        info_scroll_x.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        about_btns = ttk.Frame(info_card, style="CardBody.TFrame")
        about_btns.pack(anchor=tk.W)

        # Single Primary Action for the About view
        ttk.Button(
            about_btns,
            text=self._t("about.copy_info"),
            style="Primary.TButton",
            command=self._copy_build_info,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            about_btns,
            text=self._t("about.open_config"),
            style="Secondary.TButton",
            command=self._open_config_folder,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            about_btns,
            text=self._t("about.open_log"),
            style="Secondary.TButton",
            command=self._open_log_folder,
        ).pack(side=tk.LEFT)

        # Keyboard Shortcuts reference card
        sc_outer, sc_card = self._create_surface_card(
            view, title=self._t("about.shortcuts_card"), padding=16
        )
        sc_outer.grid(row=2, column=0, sticky="nw", pady=(12, 0))
        sc_grid = ttk.Frame(sc_card, style="CardBody.TFrame")
        sc_grid.pack(fill=tk.X)
        shortcut_rows = (
            ("F5", self._t("shortcut.scan")),
            ("Shift+F5", self._t("shortcut.rescan")),
            ("Ctrl+F", self._t("shortcut.filter")),
            ("Ctrl+N", self._t("shortcut.new_device")),
            ("Ctrl+S", self._t("shortcut.save")),
            ("Esc", self._t("shortcut.escape")),
            ("Ctrl+1 … 4", self._t("shortcut.views")),
        )
        for row_idx, (keys, desc) in enumerate(shortcut_rows):
            ttk.Label(sc_grid, text=keys, style="CardMono.TLabel", width=12).grid(
                row=row_idx, column=0, sticky=tk.W, padx=(0, 14), pady=2
            )
            ttk.Label(sc_grid, text=desc, style="Card.TLabel").grid(
                row=row_idx, column=1, sticky=tk.W, pady=2
            )

    def _bind_keyboard_shortcuts(self) -> None:
        self.root.bind("<F5>", self._shortcut_scan)
        self.root.bind("<Shift-F5>", self._shortcut_rescan)
        self.root.bind("<Control-f>", self._shortcut_focus_filter)
        self.root.bind("<Control-F>", self._shortcut_focus_filter)
        self.root.bind("<Control-n>", self._shortcut_new_device)
        self.root.bind("<Control-N>", self._shortcut_new_device)
        self.root.bind("<Control-s>", self._shortcut_save_device)
        self.root.bind("<Control-S>", self._shortcut_save_device)
        self.root.bind("<Escape>", self._shortcut_escape)
        self.root.bind("<Control-Key-1>", lambda _e: self._shortcut_switch_view("devices"))
        self.root.bind("<Control-Key-2>", lambda _e: self._shortcut_switch_view("history"))
        self.root.bind("<Control-Key-3>", lambda _e: self._shortcut_switch_view("settings"))
        self.root.bind("<Control-Key-4>", lambda _e: self._shortcut_switch_view("about"))

    def _shortcut_switch_view(self, view_key: str) -> str:
        self._switch_view(view_key)
        return "break"

    def _shortcut_scan(self, _event: object = None) -> str:
        self.start_network_scan()
        return "break"

    def _shortcut_rescan(self, _event: object = None) -> str:
        if self._active_view == "devices":
            self._rescan_selected_device()
        return "break"

    def _shortcut_focus_filter(self, _event: object = None) -> str:
        if self._active_view == "history" and hasattr(self, "hist_search_entry"):
            self.hist_search_entry.focus_set()
            self.hist_search_entry.selection_range(0, tk.END)
            return "break"
        self._switch_view("devices")
        if hasattr(self, "search_entry"):
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, tk.END)
        return "break"

    def _shortcut_new_device(self, _event: object = None) -> str:
        self._prepare_new_device_form()
        return "break"

    def _shortcut_save_device(self, _event: object = None) -> str:
        if self._active_view == "devices":
            self._save_device_from_form()
        return "break"

    def _shortcut_escape(self, _event: object = None) -> str:
        if self._is_scanning or self._is_rescanning:
            self._cancel_running_scan()
        elif self._active_view == "devices" and self.search_var.get():
            self.search_var.set("")
        elif self._active_view == "history" and self.hist_search_var.get():
            self.hist_search_var.set("")
        return "break"

    # ------------------------------------------------------------------
    # Bottom Status Bar (24-28px height, Progress, Cancel, Env, Build Info)
    # ------------------------------------------------------------------

    def _build_status_bar(self) -> None:
        bar_wrapper = ttk.Frame(self.root)
        bar_wrapper.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar_wrapper.columnconfigure(0, weight=1)

        ttk.Separator(bar_wrapper, orient=tk.HORIZONTAL).grid(
            row=0, column=0, sticky="ew"
        )

        status_height_px = int(round(STATUS_BAR_HEIGHT * self._dpi_scale()))
        self.status_bar = ttk.Frame(bar_wrapper, height=status_height_px, padding=(12, 0))
        self.status_bar.grid(row=1, column=0, sticky="ew")
        self.status_bar.pack_propagate(False)

        self.status_var = tk.StringVar(value=self._t("status.ready"))
        ttk.Label(
            self.status_bar, textvariable=self.status_var, style="StatusText.TLabel"
        ).pack(side=tk.LEFT, padx=(0, 12))

        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            self.status_bar,
            variable=self.progress_var,
            maximum=1.0,
            length=130,
            mode="determinate",
        )
        self.progress_bar.pack(side=tk.LEFT, padx=(0, 8))

        self.cancel_scan_btn = ttk.Button(
            self.status_bar,
            text=self._t("status.cancel"),
            style="StatusCancel.TButton",
            command=self._cancel_running_scan,
        )
        # Shown only while a network scan is active

        # Right side: clickable monospace Build Info + Environment badge
        self.build_info_label = ttk.Label(
            self.status_bar,
            text=self.build_info.status_bar_text,
            style="StatusMono.TLabel",
            cursor="hand2",
        )
        self.build_info_label.pack(side=tk.RIGHT, padx=(8, 0))
        self.build_info_label.bind("<Button-1>", lambda _e: self._copy_build_info())

        ttk.Separator(self.status_bar, orient=tk.VERTICAL).pack(
            side=tk.RIGHT, fill=tk.Y, pady=4, padx=4
        )

        self.env_badge_label = ttk.Label(
            self.status_bar,
            text=f"[{self._active_environment}]",
            style="Warning.TLabel" if self.db.temporary else "EnvBadge.TLabel",
            cursor="hand2",
        )
        self.env_badge_label.pack(side=tk.RIGHT, padx=(4, 4))
        self.env_badge_label.bind("<Button-1>", self._show_environment_menu)

    def _copy_build_info(self) -> None:
        info = self.build_info.format_system_info()
        self.root.clipboard_clear()
        self.root.clipboard_append(info)
        self.status_var.set(self._t("status.copied_build"))

    def _open_config_folder(self) -> None:
        config_dir = self.db.db_path.parent
        try:
            config_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(config_dir))  # type: ignore[attr-defined]
        except Exception as exc:
            self.status_var.set(f"Could not open config folder: {exc}")

    def _open_log_folder(self) -> None:
        log_dir = Path(self.build_info.log_path).parent
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(log_dir))  # type: ignore[attr-defined]
        except Exception as exc:
            self.status_var.set(f"Could not open log folder: {exc}")

    def _show_environment_menu(self, event: tk.Event) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        for env in list_environment_names(self._env_base_dir, include_temporary=True):
            prefix = "● " if env == self._active_environment else "   "
            menu.add_command(
                label=f"{prefix}{env}",
                command=lambda e=env: self._switch_environment(e),
            )
        menu.tk_popup(event.x_root, event.y_root)

    def _sync_environment_controls(self) -> None:
        names = list_environment_names(self._env_base_dir, include_temporary=True)
        regular_count = len(list_environment_names(self._env_base_dir, include_temporary=False))
        if hasattr(self, "env_combo"):
            self.env_combo.configure(values=names)
        if hasattr(self, "env_var"):
            self.env_var.set(self._active_environment)
        is_temp = is_temporary_environment(self._active_environment)
        if hasattr(self, "env_rename_btn"):
            self.env_rename_btn.configure(state=tk.DISABLED if is_temp else tk.NORMAL)
        if hasattr(self, "env_delete_btn"):
            can_delete = (not is_temp) and regular_count > 1
            self.env_delete_btn.configure(state=tk.NORMAL if can_delete else tk.DISABLED)
        if hasattr(self, "_settings_env_card_var"):
            self._settings_env_card_var.set(
                self._t("settings.card_env", env=self._active_environment)
            )
        if hasattr(self, "_settings_env_settings_card_var"):
            self._settings_env_settings_card_var.set(
                self._t("settings.card_env_settings", env=self._active_environment)
            )

    def _add_environment_dialog(self) -> None:
        if self._is_scanning or self._is_rescanning:
            self.status_var.set(
                "Finish or cancel the active scan before switching environments."
            )
            return
        name = simpledialog.askstring(
            self._t("dlg.env_add_title"),
            self._t("dlg.env_add_prompt"),
            parent=self.root,
        )
        if name is None:
            return
        try:
            created = add_environment_profile(name, base_dir=self._env_base_dir)
        except ValueError as exc:
            messagebox.showwarning(self._t("dlg.env_add_title"), str(exc), parent=self.root)
            return
        self._sync_environment_controls()
        self._switch_environment(created["name"])
        self.status_var.set(self._t("status.env_added", env=created["name"]))

    def _rename_environment_dialog(self) -> None:
        if is_temporary_environment(self._active_environment):
            return
        old_name = self._active_environment
        new_name = simpledialog.askstring(
            self._t("dlg.env_rename_title"),
            self._t("dlg.env_rename_prompt", env=old_name),
            initialvalue=old_name,
            parent=self.root,
        )
        if new_name is None or new_name.strip() == old_name:
            return
        try:
            updated = rename_environment_profile(old_name, new_name, base_dir=self._env_base_dir)
        except ValueError as exc:
            messagebox.showwarning(self._t("dlg.env_rename_title"), str(exc), parent=self.root)
            return
        final_name = updated["name"]
        self._active_environment = final_name
        self.db.settings.environment = final_name
        self.db.save()
        self.build_info = get_build_info(
            tk_version=self._tk_version,
            log_path=Path(self.build_info.log_path),
            config_path=self.db.db_path,
            environment=final_name,
        )
        self._sync_environment_controls()
        self._refresh_build_info_display()
        if self._selected_mac and self._selected_mac in self.db.devices:
            self.edit_seen_in_var.set(
                self._format_environment_sightings(self.db.devices[self._selected_mac])
            )
        self.status_var.set(self._t("status.env_renamed", old=old_name, new=final_name))

    def _delete_environment_dialog(self) -> None:
        if self._is_scanning or self._is_rescanning:
            self.status_var.set(
                "Finish or cancel the active scan before switching environments."
            )
            return
        target_env = self._active_environment
        if is_temporary_environment(target_env):
            return
        if not messagebox.askyesno(
            self._t("dlg.env_delete_title"),
            self._t("dlg.env_delete_confirm", env=target_env),
            icon="warning",
            parent=self.root,
        ):
            return
        try:
            fallback_env = delete_environment_profile(target_env, base_dir=self._env_base_dir)
        except ValueError as exc:
            messagebox.showwarning(self._t("dlg.env_delete_title"), str(exc), parent=self.root)
            return
        self._switch_environment(fallback_env, save_current=False)
        self._sync_environment_controls()
        self.status_var.set(self._t("status.env_deleted", env=target_env))

    def _on_environment_changed(self) -> None:
        if self._switching_env:
            return
        selected = normalize_environment(self.env_var.get())
        self._switch_environment(selected)

    def _switch_environment(self, target_env: str, save_current: bool = True) -> None:
        selected = normalize_environment(target_env)
        if selected == self._active_environment:
            self.env_var.set(selected)
            return
        if self._is_scanning or self._is_rescanning:
            self.env_var.set(self._active_environment)
            self.status_var.set(
                "Finish or cancel the active scan before switching environments."
            )
            return

        self._switching_env = True
        try:
            # 1. Persist current environment database before switching
            toast_enabled = bool(self.toast_var.get()) if hasattr(self, "toast_var") else self.db.settings.toast_notifications
            if save_current:
                self._sync_settings_from_ui()
                self.db.save()

            # 2. Switch to target environment database & remember choice
            is_temp = is_temporary_environment(selected)
            new_db_path = get_db_path_for_environment(
                selected, base_dir=self._env_base_dir
            )
            save_active_environment(selected, base_dir=self._env_base_dir)
            self.db = DeviceDatabase(new_db_path, temporary=is_temp)
            self.db.settings.environment = selected
            self.db.settings.nav_collapsed = self._nav_collapsed
            self.db.settings.theme_mode = self._theme_mode
            self.db.settings.language = self._language_mode
            self.db.settings.toast_notifications = toast_enabled
            self.db.save()
            self._active_environment = selected
            self._sync_environment_controls()

            # 3. Reload UI state from the new environment's database
            self._apply_db_state_to_ui()

            # 4. Update BuildInfo, Status Bar badge, Temporary indicator, and About view
            config_display: Path | str = (
                "(Temporary — in-memory, cleared on close)"
                if is_temp
                else self.db.db_path
            )
            self.build_info = get_build_info(
                tk_version=self._tk_version,
                log_path=Path(self.build_info.log_path),
                config_path=config_display,
                environment=selected,
            )
            self._refresh_build_info_display()
            self.logger.info(
                "Switched environment to %s (%s)",
                selected,
                "in-memory temporary" if is_temp else self.db.db_path,
            )
            if is_temp:
                self.status_var.set(self._t("status.switched_temp"))
            else:
                self.status_var.set(
                    self._t("status.switched_env", env=selected, count=len(self.db.devices))
                )
        finally:
            self._switching_env = False

        if not self.db.settings.subnet:
            self._detect_local_network_async()

    def _apply_db_state_to_ui(self) -> None:
        """Reload all view widgets and table state from the currently active self.db."""
        s = self.db.settings
        self.default_subnet = s.subnet
        self.subnet_var.set(s.subnet)
        self._clear_subnet_error()

        self.ports_var.set(", ".join(map(str, s.ports)))
        self.ports_error_var.set("")
        self.auto_scan_var.set(s.auto_scan_enabled)
        self.interval_var.set(self._sec_to_interval_label(s.scan_interval_sec))
        self.toast_var.set(s.toast_notifications)

        self.search_var.set(s.search_query)
        self.filter_saved_var.set(s.filter_saved_only)
        self.filter_online_var.set(s.filter_online_only)
        self.filter_changed_var.set(s.filter_changed_only)
        self._sort_col = s.sort_col or "ip"
        self._sort_desc = bool(s.sort_desc)
        hidden_set = set(s.hidden_columns)
        if len(hidden_set) >= len(DEVICE_TABLE_COLUMNS):
            hidden_set.clear()
        for col, _, _ in DEVICE_TABLE_COLUMNS:
            self._column_vars[col].set(col not in hidden_set)
        self._apply_visible_columns()

        self.hist_search_var.set(s.history_search_query)
        self.hist_type_var.set(s.history_type_filter or "ALL")
        self._hist_sort_col = s.history_sort_col or "time"
        self._hist_sort_desc = bool(s.history_sort_desc)
        hist_hidden_set = set(s.history_hidden_columns)
        if len(hist_hidden_set) >= len(HISTORY_TABLE_COLUMNS):
            hist_hidden_set.clear()
        for col, _, _ in HISTORY_TABLE_COLUMNS:
            self._hist_column_vars[col].set(col not in hist_hidden_set)
        self._update_history_headings()
        self._apply_visible_history_columns()

        self._selected_mac = s.selected_mac or None
        self._refresh_device_table()
        self._refresh_history_table()

        if self._selected_mac and self._selected_mac in self.db.devices:
            dev = self.db.devices[self._selected_mac]
            self._populate_form(dev)
            self._render_web_buttons(dev)
        else:
            self._selected_mac = None
            self._clear_form_errors()
            self.edit_name_var.set("")
            self.edit_mac_var.set("")
            self.edit_vendor_var.set("—")
            self.edit_ip_var.set("")
            self.edit_hostname_var.set("—")
            self.edit_dhcp_var.set(self._t("inspector.dhcp_no"))
            self.edit_dhcp_label.configure(style="Card.TLabel")
            self.edit_location_var.set("")
            self.edit_notes_var.set("")
            self.edit_seen_in_var.set("—")
            self.edit_saved_var.set(True)
            self.edit_mobile_var.set(False)
            self._sync_location_entry_state()
            self._render_web_buttons(None)

        self._schedule_auto_scan_if_enabled()

    def _refresh_build_info_display(self) -> None:
        is_temp = self.db.temporary
        self.env_badge_label.configure(
            text=f"[{self._active_environment}]",
            style="Warning.TLabel" if is_temp else "EnvBadge.TLabel",
        )
        if hasattr(self, "temp_mode_badge"):
            if is_temp:
                if not self.temp_mode_badge.winfo_ismapped():
                    self.temp_mode_badge.pack(side=tk.LEFT, padx=(12, 0))
            else:
                self.temp_mode_badge.pack_forget()
        self.build_info_label.configure(text=self.build_info.status_bar_text)
        self.system_info_text.configure(state=tk.NORMAL)
        self.system_info_text.delete("1.0", tk.END)
        self.system_info_text.insert("1.0", self.build_info.format_system_info())
        self.system_info_text.configure(state=tk.DISABLED)

    def _cleanup_current_environment(self, confirm: bool = True) -> int:
        if self._is_scanning or self._is_rescanning:
            self.status_var.set(
                "Finish or cancel the active scan before cleaning up the environment."
            )
            return 0
        count = len(self.db.devices)
        if count == 0:
            if confirm:
                messagebox.showinfo(
                    self._t("dlg.cleanup_title"),
                    self._t("dlg.cleanup_empty", env=self._active_environment),
                    parent=self.root,
                )
            self.status_var.set(
                self._t("dlg.cleanup_empty", env=self._active_environment)
            )
            return 0
        if confirm and not messagebox.askyesno(
            self._t("dlg.cleanup_title"),
            self._t("dlg.cleanup_confirm", count=count, env=self._active_environment),
            icon="warning",
            parent=self.root,
        ):
            return 0

        removed = self.db.clear_devices()
        self._selected_mac = None
        self._clear_form_errors()
        self.edit_name_var.set("")
        self.edit_mac_var.set("")
        self.edit_vendor_var.set("—")
        self.edit_ip_var.set("")
        self.edit_hostname_var.set("—")
        self.edit_dhcp_var.set(self._t("inspector.dhcp_no"))
        self.edit_dhcp_label.configure(style="Card.TLabel")
        self.edit_location_var.set("")
        self.edit_notes_var.set("")
        self.edit_seen_in_var.set("—")
        self.edit_saved_var.set(True)
        self.edit_mobile_var.set(False)
        self._sync_location_entry_state()
        self._render_web_buttons(None)
        self._refresh_device_table()
        self._refresh_history_table()
        self.logger.info(
            "Cleaned up environment %s (%d device(s) removed)",
            self._active_environment,
            removed,
        )
        self.status_var.set(
            self._t("status.cleared_env", count=removed, env=self._active_environment)
        )
        return removed

    def _prune_offline_unsaved_devices(self, confirm: bool = True) -> int:
        if self._is_scanning or self._is_rescanning:
            self.status_var.set(
                "Finish or cancel the active scan before cleaning up the environment."
            )
            return 0
        candidates = [
            d for d in self.db.devices.values() if (not d.saved) and (not d.online)
        ]
        count = len(candidates)
        if count == 0:
            if confirm:
                messagebox.showinfo(
                    self._t("dlg.prune_title"),
                    self._t("dlg.prune_empty", env=self._active_environment),
                    parent=self.root,
                )
            self.status_var.set(
                self._t("dlg.prune_empty", env=self._active_environment)
            )
            return 0
        if confirm and not messagebox.askyesno(
            self._t("dlg.prune_title"),
            self._t("dlg.prune_confirm", count=count, env=self._active_environment),
            icon="warning",
            parent=self.root,
        ):
            return 0

        removed = self.db.prune_offline_unsaved_devices()
        if self._selected_mac and self._selected_mac not in self.db.devices:
            self._prepare_new_device_form()
        self._refresh_device_table()
        self._refresh_history_table()
        self.logger.info(
            "Pruned %d offline unsaved device(s) from environment %s",
            removed,
            self._active_environment,
        )
        self.status_var.set(
            self._t("status.pruned_env", count=removed, env=self._active_environment)
        )
        return removed

    # ------------------------------------------------------------------
    # Non-Blocking Startup Network Detection
    # ------------------------------------------------------------------

    def _detect_local_network_async(self) -> None:
        def worker() -> None:
            local_ip, auto_subnet = detect_local_ip_and_subnet()
            adapters = list_local_ipv4_adapters()
            subnets: list[str] = []
            for adapter in adapters:
                s = adapter.get("subnet", "").strip()
                if s and s not in subnets:
                    subnets.append(s)
            if auto_subnet and auto_subnet not in subnets:
                subnets.insert(0, auto_subnet)
            self._run_on_ui(
                self._on_local_network_detected, local_ip, auto_subnet, subnets
            )

        threading.Thread(target=worker, daemon=True).start()

    def _on_local_network_detected(
        self,
        local_ip: str,
        auto_subnet: str,
        detected_subnets: list[str] | None = None,
    ) -> None:
        self.local_ip = local_ip
        if not self.default_subnet:
            self.default_subnet = auto_subnet
        if detected_subnets:
            current = self.subnet_var.get().strip()
            options = list(detected_subnets)
            if current and current not in options:
                options.insert(0, current)
            self.subnet_entry.configure(values=options)
        if not self.subnet_var.get().strip() and auto_subnet:
            self.subnet_var.set(auto_subnet)
        if not self._is_scanning and not self._is_rescanning:
            matched_env = (
                None
                if self.db.temporary
                else find_environment_for_subnet(
                    auto_subnet,
                    base_dir=self._env_base_dir,
                    exclude_env=self._active_environment,
                )
            )
            if matched_env:
                self.status_var.set(
                    self._t(
                        "status.ready_env_hint",
                        ip=self.local_ip,
                        env=matched_env,
                        subnet=auto_subnet,
                        active=self._active_environment,
                    )
                )
            else:
                self.status_var.set(self._t("status.ready_ip", ip=self.local_ip))

    # ------------------------------------------------------------------
    # Table Population & Sorting
    # ------------------------------------------------------------------

    def _apply_visible_columns(self) -> None:
        visible = [
            col for col, _, _ in DEVICE_TABLE_COLUMNS if self._column_vars[col].get()
        ]
        if not visible:
            first_col = DEVICE_TABLE_COLUMNS[0][0]
            self._column_vars[first_col].set(True)
            visible = [first_col]
        self.tree.configure(displaycolumns=visible)

    def _toggle_column_visibility(self, col: str) -> None:
        visible = [
            c for c, _, _ in DEVICE_TABLE_COLUMNS if self._column_vars[c].get()
        ]
        if not visible:
            # Keep at least one column visible
            self._column_vars[col].set(True)
            self.status_var.set("At least one column must remain visible.")
            return
        self._apply_visible_columns()
        self.db.settings.hidden_columns = [
            c for c, _, _ in DEVICE_TABLE_COLUMNS if not self._column_vars[c].get()
        ]
        self.db.save()

    def _show_all_columns(self) -> None:
        for var in self._column_vars.values():
            var.set(True)
        self._apply_visible_columns()
        self.db.settings.hidden_columns = []
        self.db.save()
        self.status_var.set("All device table columns are now visible.")

    def _sort_by_column(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = False
        self.db.settings.sort_col = self._sort_col
        self.db.settings.sort_desc = self._sort_desc
        self.db.save()
        self._refresh_device_table()

    def _on_filter_changed(self) -> None:
        if self._switching_env:
            return
        self.db.settings.search_query = self.search_var.get()
        self.db.settings.filter_saved_only = self.filter_saved_var.get()
        self.db.settings.filter_online_only = self.filter_online_var.get()
        self.db.settings.filter_changed_only = self.filter_changed_var.get()
        self.db.save()
        self._refresh_device_table()

    def _device_sort_key(self, dev: Device) -> tuple:
        col = self._sort_col
        if col == "ip":
            try:
                ip_val = int(ipaddress.IPv4Address(dev.ip))
            except Exception:
                ip_val = 9999999999
            return (ip_val, dev.mac)
        if col == "name":
            return (dev.display_name.lower(), dev.mac)
        if col == "location":
            return (self._format_location(dev).lower(), dev.display_name.lower(), dev.mac)
        if col == "mac":
            return (dev.mac,)
        if col == "vendor":
            return (dev.manufacturer.lower(), dev.mac)
        if col == "status":
            return (not dev.has_unacknowledged_change, not dev.online, dev.display_name.lower())
        if col == "saved":
            return (not dev.saved, dev.display_name.lower())
        if col == "ports":
            return (-len(dev.open_ports), dev.open_ports)
        return (dev.last_changed or dev.last_seen, dev.mac)

    def _refresh_device_table(self) -> None:
        query = self.search_var.get().strip().lower()
        only_saved = self.filter_saved_var.get()
        only_online = self.filter_online_var.get()
        only_changed = self.filter_changed_var.get()

        all_devices = list(self.db.devices.values())
        total_count = len(all_devices)
        saved_count = sum(1 for d in all_devices if d.saved)
        online_count = sum(1 for d in all_devices if d.online)
        offline_saved_count = sum(1 for d in all_devices if d.saved and not d.online)
        alert_count = sum(1 for d in all_devices if d.has_unacknowledged_change)
        dhcp_devs = [d for d in all_devices if d.online and d.is_dhcp_server]
        if len(dhcp_devs) == 1:
            dhcp_summary = f"DHCP: {dhcp_devs[0].ip}"
            dhcp_tile_val = dhcp_devs[0].ip
        elif len(dhcp_devs) > 1:
            dhcp_summary = f"DHCP: {len(dhcp_devs)}!"
            dhcp_tile_val = self._t("kpi.dhcp_multi", count=len(dhcp_devs))
        else:
            dhcp_summary = "DHCP: —"
            dhcp_tile_val = "—"

        self.summary_var.set(
            f"Total: {total_count}  |  Saved: {saved_count}  |  "
            f"Online: {online_count}  |  Offline: {offline_saved_count}  |  "
            f"{dhcp_summary}  |  Alerts: {alert_count}"
        )
        if self._kpi_tiles:
            self._kpi_tiles["online"]["val_var"].set(str(online_count))  # type: ignore[union-attr]
            self._kpi_tiles["saved"]["val_var"].set(str(saved_count))  # type: ignore[union-attr]
            self._kpi_tiles["offline"]["val_var"].set(str(offline_saved_count))  # type: ignore[union-attr]
            self._kpi_tiles["alerts"]["val_var"].set(str(alert_count))  # type: ignore[union-attr]
            self._kpi_tiles["dhcp"]["val_var"].set(dhcp_tile_val)  # type: ignore[union-attr]
            self._update_kpi_tile_styles()

        filtered: list[Device] = []
        for dev in all_devices:
            if only_saved and not dev.saved:
                continue
            if only_online and not dev.online:
                continue
            if only_changed and not dev.has_unacknowledged_change:
                continue
            if query:
                ports_str = ",".join(map(str, dev.open_ports))
                dhcp_token = "dhcp" if dev.is_dhcp_server else ""
                mobile_token = "mobile personal" if dev.is_mobile else ""
                haystack = (
                    f"{dev.name} {dev.hostname} {dev.location} {mobile_token} "
                    f"{dev.mac} {dev.manufacturer} {dev.ip} {ports_str} "
                    f"{dev.notes} {dhcp_token}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(dev)

        filtered.sort(key=self._device_sort_key, reverse=self._sort_desc)

        # Update Treeview rows in-place to avoid flicker and preserve scroll position
        current_order = list(self.tree.get_children())
        desired_macs = [dev.mac for dev in filtered]
        desired_set = set(desired_macs)
        order_changed = current_order != desired_macs

        for existing_id in current_order:
            if existing_id not in desired_set:
                self.tree.delete(existing_id)

        for idx, dev in enumerate(filtered):
            status_str = self._format_status(dev)
            saved_str = self._t("val.saved") if dev.saved else self._t("val.discovered")
            location_str = self._format_location(dev)
            ports_str = (
                ", ".join(map(str, dev.open_ports)) if dev.open_ports else "—"
            )
            urls = [u for _, u in dev.web_urls()]
            web_str = ", ".join(urls) if urls else "—"
            change_str = (
                localize_change_summary(dev.last_change_summary, self._lang)
                if dev.last_change_summary
                else (
                    self._t("val.seen", ts=dev.last_seen)
                    if dev.last_seen
                    else self._t("val.never_seen")
                )
            )
            row_values = (
                status_str,
                saved_str,
                dev.display_name,
                location_str,
                dev.mac,
                localize_manufacturer(dev.manufacturer, self._lang),
                dev.ip or "—",
                ports_str,
                web_str,
                change_str,
            )
            tag = self._row_tag(dev, idx)
            if self.tree.exists(dev.mac):
                if tuple(self.tree.item(dev.mac, "values")) != row_values or tuple(
                    self.tree.item(dev.mac, "tags")
                ) != (tag,):
                    self.tree.item(dev.mac, values=row_values, tags=(tag,))
                if order_changed:
                    self.tree.move(dev.mac, "", idx)
            else:
                self.tree.insert(
                    "",
                    idx,
                    iid=dev.mac,
                    values=row_values,
                    tags=(tag,),
                )

        if self._selected_mac and self.tree.exists(self._selected_mac):
            current_sel = self.tree.selection()
            if current_sel != (self._selected_mac,):
                self._suppress_tree_select = True
                try:
                    self.tree.selection_set(self._selected_mac)
                finally:
                    self._suppress_tree_select = False

    def _format_location(self, dev: Device) -> str:
        loc = dev.location.strip()
        if dev.is_mobile and loc:
            return self._t("val.mobile_loc", loc=loc)
        if dev.is_mobile:
            return self._t("val.mobile")
        return loc or "—"

    def _format_status(self, dev: Device) -> str:
        prefix = "! " if dev.has_unacknowledged_change else ""
        state = f"● {self._t('val.online')}" if dev.online else f"○ {self._t('val.offline')}"
        dhcp_badge = " · DHCP" if (dev.online and dev.is_dhcp_server) else ""
        return f"{prefix}{state}{dhcp_badge}"

    @staticmethod
    def _row_tag(dev: Device, row_idx: int = 0) -> str:
        if dev.has_unacknowledged_change:
            return "changed"
        parity = "even" if row_idx % 2 == 0 else "odd"
        return f"row_{parity}" if dev.online else f"row_{parity}_offline"

    def _apply_visible_history_columns(self) -> None:
        visible = [
            col for col, _, _ in HISTORY_TABLE_COLUMNS if self._hist_column_vars[col].get()
        ]
        if not visible:
            first_col = HISTORY_TABLE_COLUMNS[0][0]
            self._hist_column_vars[first_col].set(True)
            visible = [first_col]
        self.hist_tree.configure(displaycolumns=visible)

    def _toggle_history_column_visibility(self, col: str) -> None:
        visible = [
            c for c, _, _ in HISTORY_TABLE_COLUMNS if self._hist_column_vars[c].get()
        ]
        if not visible:
            self._hist_column_vars[col].set(True)
            self.status_var.set("At least one history column must remain visible.")
            return
        self._apply_visible_history_columns()
        self.db.settings.history_hidden_columns = [
            c for c, _, _ in HISTORY_TABLE_COLUMNS if not self._hist_column_vars[c].get()
        ]
        self.db.save()

    def _show_all_history_columns(self) -> None:
        for var in self._hist_column_vars.values():
            var.set(True)
        self._apply_visible_history_columns()
        self.db.settings.history_hidden_columns = []
        self.db.save()
        self.status_var.set("All history table columns are now visible.")

    def _get_visible_column_info(
        self, tree: ttk.Treeview, columns_meta: list[tuple[str, str, int]]
    ) -> list[tuple[str, str, int]]:
        col_index = {col: idx for idx, (col, _, _) in enumerate(columns_meta)}
        col_label = {col: label for col, label, _ in columns_meta}
        raw_display = tree.cget("displaycolumns")
        if raw_display == ("#all",) or raw_display == "#all" or not raw_display:
            visible_cols = [col for col, _, _ in columns_meta]
        else:
            visible_cols = [str(c) for c in raw_display if str(c) in col_index]
        return [(c, col_label[c], col_index[c]) for c in visible_cols]

    def _get_clicked_cell(
        self,
        tree: ttk.Treeview,
        event: tk.Event,
        row_id: str,
        columns_meta: list[tuple[str, str, int]],
    ) -> tuple[str, str] | None:
        col_ref = tree.identify_column(event.x)
        if not col_ref or not col_ref.startswith("#"):
            return None
        try:
            disp_idx = int(col_ref[1:]) - 1
        except ValueError:
            return None
        visible = self._get_visible_column_info(tree, columns_meta)
        if disp_idx < 0 or disp_idx >= len(visible):
            return None
        _col_id, label, full_idx = visible[disp_idx]
        values = tree.item(row_id, "values")
        if full_idx < len(values):
            val = str(values[full_idx]).strip()
            if val and val != "—":
                return (label, val)
        return None

    def _copy_tree_rows(
        self,
        tree: ttk.Treeview,
        columns_meta: list[tuple[str, str, int]],
        row_ids: list[str] | tuple[str, ...],
        include_header: bool = False,
        label_name: str = "row",
    ) -> None:
        if not row_ids:
            self.status_var.set(f"Select a {label_name} to copy.")
            return
        visible = self._get_visible_column_info(tree, columns_meta)
        lines: list[str] = []
        if include_header:
            lines.append("\t".join(label for _, label, _ in visible))
        for rid in row_ids:
            vals = tree.item(rid, "values")
            row_cells = [
                str(vals[full_idx]) if full_idx < len(vals) else ""
                for _, _, full_idx in visible
            ]
            lines.append("\t".join(row_cells))
        payload = "\n".join(lines)
        self.root.clipboard_clear()
        self.root.clipboard_append(payload)
        if len(row_ids) == 1 and not include_header:
            self.status_var.set(f"Copied selected {label_name} to clipboard.")
        else:
            self.status_var.set(f"Copied {len(row_ids)} {label_name}(s) to clipboard.")

    def _copy_selected_device_row(self) -> None:
        self._copy_tree_rows(
            self.tree,
            DEVICE_TABLE_COLUMNS,
            self.tree.selection(),
            include_header=False,
            label_name="device row",
        )

    def _copy_selected_history_row(self) -> None:
        self._copy_tree_rows(
            self.hist_tree,
            HISTORY_TABLE_COLUMNS,
            self.hist_tree.selection(),
            include_header=False,
            label_name="history row",
        )

    def _copy_all_visible_rows(self, tree: ttk.Treeview, table_kind: str) -> None:
        columns_meta = (
            self._device_columns_meta()
            if table_kind == "devices"
            else self._history_columns_meta()
        )
        label_name = "device row" if table_kind == "devices" else "history row"
        self._copy_tree_rows(
            tree,
            columns_meta,
            tree.get_children(),
            include_header=True,
            label_name=label_name,
        )

    def _on_hist_tree_right_click(self, event: tk.Event) -> None:
        if self.hist_tree.identify_region(event.x, event.y) == "heading":
            self.hist_columns_menu.tk_popup(event.x_root, event.y_root)
            return
        row_id = self.hist_tree.identify_row(event.y)
        if not row_id:
            return
        self.hist_tree.selection_set(row_id)
        values = self.hist_tree.item(row_id, "values")
        clicked_cell = self._get_clicked_cell(
            self.hist_tree, event, row_id, HISTORY_TABLE_COLUMNS
        )

        menu = tk.Menu(self.root, tearoff=0)
        if clicked_cell is not None:
            col_label, cell_val = clicked_cell
            preview = cell_val if len(cell_val) <= 36 else f"{cell_val[:33]}..."
            menu.add_command(
                label=f"📋  Copy {col_label} ({preview})",
                command=lambda v=cell_val: self._copy_to_clipboard(v),
            )
        menu.add_command(
            label="📋  Copy Row (Tab-Separated)",
            command=lambda r=row_id: self._copy_tree_rows(
                self.hist_tree,
                HISTORY_TABLE_COLUMNS,
                [r],
                include_header=False,
                label_name="history row",
            ),
        )
        if len(values) > 3 and str(values[3]).strip():
            mac_val = str(values[3]).strip()
            menu.add_command(
                label=f"📋  Copy MAC Address ({mac_val})",
                command=lambda m=mac_val: self._copy_to_clipboard(m),
            )
        menu.add_separator()
        menu.add_command(
            label="📋  Copy All Visible Rows (with Headers)",
            command=lambda: self._copy_all_visible_rows(self.hist_tree, "history"),
        )
        menu.tk_popup(event.x_root, event.y_root)

    def _update_history_headings(self) -> None:
        arrow = " ▼" if self._hist_sort_desc else " ▲"
        for col, label, _width in self._history_columns_meta():
            heading_text = f"{label}{arrow}" if col == self._hist_sort_col else label
            self.hist_tree.heading(col, text=heading_text)

    def _sort_history_by_column(self, col: str) -> None:
        if self._hist_sort_col == col:
            self._hist_sort_desc = not self._hist_sort_desc
        else:
            self._hist_sort_col = col
            self._hist_sort_desc = col == "time"
        self.db.settings.history_sort_col = self._hist_sort_col
        self.db.settings.history_sort_desc = self._hist_sort_desc
        self.db.save()
        self._update_history_headings()
        self._refresh_history_table()

    def _on_history_filter_changed(self) -> None:
        if self._switching_env:
            return
        self.db.settings.history_search_query = self.hist_search_var.get()
        self.db.settings.history_type_filter = self.hist_type_var.get() or "ALL"
        self.db.save()
        self._refresh_history_table()

    def _history_sort_key(self, evt: ChangeEvent) -> tuple:
        col = self._hist_sort_col
        if col == "type":
            return (evt.change_type.lower(), evt.timestamp)
        if col == "device":
            return (evt.device_name.lower(), evt.timestamp)
        if col == "mac":
            return (evt.mac.lower(), evt.timestamp)
        if col == "old":
            return (evt.old_value.lower(), evt.timestamp)
        if col == "new":
            return (evt.new_value.lower(), evt.timestamp)
        if col == "desc":
            return (evt.description.lower(), evt.timestamp)
        return (evt.timestamp, evt.mac)

    def _refresh_history_table(self) -> None:
        query = self.hist_search_var.get().strip().lower()
        type_filter = (self.hist_type_var.get() or "ALL").strip()

        all_events = list(self.db.history)
        filtered: list[ChangeEvent] = []
        for evt in all_events:
            if type_filter != "ALL" and evt.change_type != type_filter:
                continue
            if query:
                haystack = (
                    f"{evt.timestamp} {evt.change_type} {evt.device_name} "
                    f"{evt.mac} {evt.old_value} {evt.new_value} {evt.description}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(evt)

        filtered.sort(key=self._history_sort_key, reverse=self._hist_sort_desc)
        shown = filtered[:200]

        self.hist_summary_var.set(
            self._t(
                "history.showing",
                shown=len(shown),
                filtered=len(filtered),
                total=len(all_events),
            )
        )

        self.hist_tree.delete(*self.hist_tree.get_children())
        for evt in shown:
            self.hist_tree.insert(
                "",
                tk.END,
                values=(
                    evt.timestamp,
                    evt.change_type,
                    evt.device_name,
                    evt.mac,
                    evt.old_value,
                    evt.new_value,
                    evt.description,
                ),
                tags=(evt.change_type,),
            )

    # ------------------------------------------------------------------
    # Device Selection & Web-Management Actions
    # ------------------------------------------------------------------

    def _on_tree_select(self, _event: object = None) -> None:
        if self._suppress_tree_select:
            return
        sel = self.tree.selection()
        if not sel:
            return
        mac = sel[0]
        dev = self.db.devices.get(mac)
        if dev is None:
            return
        self._selected_mac = mac
        self._populate_form(dev)
        self._render_web_buttons(dev)

    def _clear_field_error(self, field: str) -> None:
        if field == "name":
            self.name_error_var.set("")
            if hasattr(self, "name_error_label"):
                self.name_error_label.grid_remove()
        elif field == "mac":
            self.mac_error_var.set("")
            if hasattr(self, "mac_error_label"):
                self.mac_error_label.grid_remove()
        elif field == "ip":
            self.ip_error_var.set("")
            if hasattr(self, "ip_error_label"):
                self.ip_error_label.grid_remove()

    def _clear_form_errors(self) -> None:
        self._clear_field_error("name")
        self._clear_field_error("mac")
        self._clear_field_error("ip")

    def _clear_subnet_error(self) -> None:
        self.subnet_error_var.set("")
        if hasattr(self, "subnet_error_label"):
            self.subnet_error_label.grid_remove()

    def _populate_form(self, dev: Device) -> None:
        self._clear_form_errors()
        self.edit_name_var.set(dev.name)
        self.edit_mac_var.set(dev.mac)
        self.edit_vendor_var.set(
            localize_manufacturer(dev.manufacturer, self._lang) if dev.manufacturer else "—"
        )
        self.edit_ip_var.set(dev.ip)
        self.edit_hostname_var.set(dev.hostname or "—")
        if dev.online and dev.is_dhcp_server:
            self.edit_dhcp_var.set(self._t("inspector.dhcp_active"))
            self.edit_dhcp_label.configure(style="CardSuccess.TLabel")
        elif dev.is_dhcp_server:
            self.edit_dhcp_var.set(self._t("inspector.dhcp_offline"))
            self.edit_dhcp_label.configure(style="CardWarning.TLabel")
        else:
            self.edit_dhcp_var.set(self._t("inspector.dhcp_no"))
            self.edit_dhcp_label.configure(style="Card.TLabel")
        self.edit_location_var.set(dev.location)
        self.edit_notes_var.set(dev.notes)
        self.edit_seen_in_var.set(self._format_environment_sightings(dev))
        self.edit_saved_var.set(True if dev.saved else True)
        self.edit_mobile_var.set(bool(dev.is_mobile))
        self._sync_location_entry_state()

    def _format_environment_sightings(self, dev: Device) -> str:
        sightings = get_device_environment_sightings(
            mac=dev.mac,
            base_dir=self._env_base_dir,
            active_env=self._active_environment,
            active_device=dev,
        )
        if not sightings:
            return "—"
        lines: list[str] = []
        for entry in sightings:
            env_name = entry["environment"]
            first_raw = entry["first_seen"]
            last_raw = entry["last_seen"]
            first_short = first_raw[:16] if len(first_raw) >= 16 else first_raw
            last_short = last_raw[:16] if len(last_raw) >= 16 else last_raw
            if first_short and last_short and first_short != last_short:
                lines.append(f"{env_name}: {first_short} → {last_short}")
            elif last_short or first_short:
                lines.append(f"{env_name}: {last_short or first_short}")
            else:
                lines.append(f"{env_name}: {self._t('val.never_seen')}")
        return "\n".join(lines)

    def _sync_location_entry_state(self) -> None:
        if not hasattr(self, "location_entry"):
            return
        if self.edit_mobile_var.get():
            self.location_entry.configure(state=tk.DISABLED)
        else:
            self.location_entry.configure(state=tk.NORMAL)

    def _render_web_buttons(self, dev: Device | None, force: bool = False) -> None:
        new_state = (
            None
            if dev is None
            else (
                dev.mac,
                dev.online,
                dev.ip,
                tuple(dev.open_ports),
                "" if dev.online else dev.last_seen,
                self._is_dark_mode,
                self._lang,
            )
        )
        if not force and new_state == self._web_buttons_state and self.web_buttons_container.winfo_children():
            return
        self._web_buttons_state = new_state

        for child in self.web_buttons_container.winfo_children():
            child.destroy()

        if dev is None:
            ttk.Label(
                self.web_buttons_container,
                text=self._t("web.empty"),
                style="CardMuted.TLabel",
                wraplength=260,
            ).pack(anchor=tk.W, pady=6)
            return

        if not dev.online:
            wol_frame = ttk.Frame(self.web_buttons_container, style="CardBody.TFrame")
            wol_frame.pack(fill=tk.X)
            ttk.Label(
                wol_frame,
                text=self._t("web.offline_notice"),
                style="CardError.TLabel",
                wraplength=260,
            ).pack(anchor=tk.W, pady=(0, 4))
            last_online_text = (
                self._t("web.last_seen", ts=dev.last_seen)
                if dev.last_seen.strip()
                else self._t("web.never_seen_online")
            )
            ttk.Label(
                wol_frame,
                text=last_online_text,
                style="CardMono.TLabel" if dev.last_seen.strip() else "CardMuted.TLabel",
                wraplength=260,
            ).pack(anchor=tk.W, pady=(0, 6))
            if is_valid_mac(dev.mac):
                if is_randomized_mac(dev.mac):
                    ttk.Label(
                        wol_frame,
                        text=self._t("web.wol_random_mac"),
                        style="CardMuted.TLabel",
                        wraplength=260,
                    ).pack(anchor=tk.W, pady=(0, 4))
                else:
                    ttk.Button(
                        wol_frame,
                        text=self._t("web.send_wol", mac=dev.mac),
                        style="Secondary.TButton",
                        command=lambda d=dev: self._send_wol_to_device(d),
                    ).pack(fill=tk.X, pady=(0, 4))
            if dev.open_ports:
                last_ports = ", ".join(map(str, dev.open_ports))
                ttk.Label(
                    wol_frame,
                    text=self._t("web.last_ports", ports=last_ports),
                    style="CardMuted.TLabel",
                    wraplength=260,
                ).pack(anchor=tk.W)
            return

        urls = dev.web_urls()
        # Always reserve bottom space for direct HTTP/HTTPS buttons first so they are never clipped
        if dev.ip:
            direct_frame = ttk.Frame(self.web_buttons_container, style="CardBody.TFrame")
            direct_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
            direct_frame.columnconfigure(0, weight=1)
            direct_frame.columnconfigure(1, weight=1)
            ttk.Button(
                direct_frame,
                text=f"http://{dev.ip}",
                style="Secondary.TButton",
                command=lambda ip=dev.ip: webbrowser.open(f"http://{ip}"),
            ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
            ttk.Button(
                direct_frame,
                text=f"https://{dev.ip}",
                style="Secondary.TButton",
                command=lambda ip=dev.ip: webbrowser.open(f"https://{ip}"),
            ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        if urls:
            canvas_frame = ttk.Frame(self.web_buttons_container, style="CardBody.TFrame")
            canvas_frame.pack(fill=tk.BOTH, expand=True)

            canvas = tk.Canvas(
                canvas_frame,
                borderwidth=0,
                highlightthickness=0,
                height=68,
                bg=self._palette["surface"],
            )
            scrollbar = ttk.Scrollbar(
                canvas_frame, orient=tk.VERTICAL, command=canvas.yview
            )
            ports_inner = ttk.Frame(canvas, style="CardBody.TFrame")
            canvas_window = canvas.create_window(
                (0, 0), window=ports_inner, anchor="nw"
            )

            def _sync_scroll_state(_event: object = None) -> None:
                bbox = canvas.bbox("all")
                if bbox is None:
                    return
                canvas.configure(scrollregion=bbox)
                content_h = bbox[3] - bbox[1]
                view_h = canvas.winfo_height()
                if content_h > view_h > 1:
                    if not scrollbar.winfo_ismapped():
                        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                else:
                    if scrollbar.winfo_ismapped():
                        scrollbar.pack_forget()

            def _on_canvas_configure(event: tk.Event) -> None:
                canvas.itemconfigure(canvas_window, width=event.width)
                _sync_scroll_state()

            def _on_mousewheel(event: tk.Event) -> None:
                if scrollbar.winfo_ismapped():
                    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

            ports_inner.bind("<Configure>", _sync_scroll_state)
            canvas.bind("<Configure>", _on_canvas_configure)
            canvas.bind("<MouseWheel>", _on_mousewheel)
            ports_inner.bind("<MouseWheel>", _on_mousewheel)
            canvas.configure(yscrollcommand=scrollbar.set)

            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            cols = 2 if len(urls) > 2 else 1
            for col_idx in range(cols):
                ports_inner.columnconfigure(col_idx, weight=1)

            for idx, (port, url) in enumerate(urls):
                label_text = self._format_port_button_label(
                    port, url, compact=(cols == 2)
                )
                btn = ttk.Button(
                    ports_inner,
                    text=label_text,
                    style="Web.TButton",
                    command=lambda ip=dev.ip, p=port, u=url: self._open_port_action(
                        ip, p, u
                    ),
                )
                btn.bind("<MouseWheel>", _on_mousewheel)
                r, c = divmod(idx, cols)
                pad_x = (
                    (0, 4)
                    if (cols == 2 and c == 0)
                    else ((4, 0) if cols == 2 else (0, 0))
                )
                btn.grid(row=r, column=c, sticky="ew", padx=pad_x, pady=2)
        elif dev.ip:
            ttk.Label(
                self.web_buttons_container,
                text=self._t("web.no_ports"),
                style="CardMuted.TLabel",
                wraplength=260,
            ).pack(anchor=tk.W, pady=(0, 8))

    @staticmethod
    def _format_port_button_label(port: int, url: str, compact: bool = False) -> str:
        if port in RDP_PORTS or url.startswith("rdp://"):
            return f"🖥 Port {port} (RDP)" if compact else f"🖥 RDP :{port} ({url})"
        if port in SSH_PORTS or url.startswith("ssh://"):
            return f"💻 Port {port} (SSH)" if compact else f"💻 SSH :{port} ({url})"
        icon = "🔒" if url.startswith("https://") else "🌐"
        proto = "HTTPS" if url.startswith("https://") else "HTTP"
        return f"{icon} Port {port} ({proto})" if compact else f"{icon} :{port} ({url})"

    def _open_port_action(self, ip: str, port: int, url: str) -> None:
        if port in RDP_PORTS or url.startswith("rdp://"):
            target = ip if port == 3389 else f"{ip}:{port}"
            try:
                subprocess.Popen(["mstsc.exe", f"/v:{target}"])
                self.status_var.set(
                    f"🖥 Launched Remote Desktop (mstsc.exe) for {target}"
                )
            except Exception as exc:
                messagebox.showerror(
                    "RDP Launch Error",
                    f"Failed to launch Remote Desktop (mstsc.exe) for {target}:\n{exc}",
                    parent=self.root,
                )
            return

        if port in SSH_PORTS or url.startswith("ssh://"):
            try:
                ssh_cmd = ["ssh", ip] if port == 22 else ["ssh", "-p", str(port), ip]
                subprocess.Popen(
                    ["cmd.exe", "/c", "start", f"SSH {ip}", *ssh_cmd]
                )
                self.status_var.set(f"💻 Launched SSH session for {ip}:{port}")
            except Exception as exc:
                messagebox.showerror(
                    "SSH Launch Error",
                    f"Failed to launch SSH client for {ip}:\n{exc}",
                    parent=self.root,
                )
            return

        webbrowser.open(url)
        self.status_var.set(f"🌐 Opened {url} in browser")

    def _on_tree_double_click(self, event: tk.Event) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        dev = self.db.devices.get(sel[0])
        if dev is None:
            return
        if dev.saved and not dev.online:
            self._show_port_context_menu(event, dev, dev.web_urls())
            return
        if not dev.ip:
            return
        urls = dev.web_urls()
        if not urls:
            webbrowser.open(f"http://{dev.ip}")
        elif len(urls) == 1:
            port, url = urls[0]
            self._open_port_action(dev.ip, port, url)
        else:
            self._show_port_context_menu(event, dev, urls)

    def _on_tree_right_click(self, event: tk.Event) -> None:
        if self.tree.identify_region(event.x, event.y) == "heading":
            self.columns_menu.tk_popup(event.x_root, event.y_root)
            return
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        self.tree.selection_set(row_id)
        dev = self.db.devices.get(row_id)
        if dev is None:
            return
        self._show_port_context_menu(event, dev, dev.web_urls())

    def _show_port_context_menu(
        self, event: tk.Event, dev: Device, urls: list[tuple[int, str]]
    ) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(
            label=f"{dev.display_name} ({dev.ip or dev.mac})",
            state=tk.DISABLED,
        )
        menu.add_separator()
        if dev.saved and not dev.online:
            menu.add_command(
                label=f"⚡  Send Wake-on-LAN (WoL) Magic Packet ({dev.mac})",
                command=lambda d=dev: self._send_wol_to_device(d),
            )
            if urls or dev.ip:
                menu.add_separator()
        if urls:
            for port, url in urls:
                if port in RDP_PORTS or url.startswith("rdp://"):
                    item_label = f"🖥  Open RDP Client ({dev.ip}:{port})"
                elif port in SSH_PORTS or url.startswith("ssh://"):
                    item_label = f"💻  Open SSH Terminal ({dev.ip}:{port})"
                else:
                    icon = "🔒" if url.startswith("https://") else "🌐"
                    item_label = f"{icon}  Open {url}  (Port {port})"
                menu.add_command(
                    label=item_label,
                    command=lambda ip=dev.ip, p=port, u=url: self._open_port_action(
                        ip, p, u
                    ),
                )
            web_only = [
                (p, u)
                for p, u in urls
                if u.startswith("http://") or u.startswith("https://")
            ]
            if len(web_only) > 1:
                menu.add_separator()
                menu.add_command(
                    label=f"🚀  Open All {len(web_only)} Web Ports in Browser",
                    command=lambda u_list=web_only: [
                        webbrowser.open(u) for _, u in u_list
                    ],
                )
        elif dev.ip:
            menu.add_command(
                label=f"🌐  Open http://{dev.ip}",
                command=lambda ip=dev.ip: webbrowser.open(f"http://{ip}"),
            )
            menu.add_command(
                label=f"🔒  Open https://{dev.ip}",
                command=lambda ip=dev.ip: webbrowser.open(f"https://{ip}"),
            )

        menu.add_separator()
        clicked_cell = self._get_clicked_cell(
            self.tree, event, dev.mac, DEVICE_TABLE_COLUMNS
        )
        if clicked_cell is not None:
            col_label, cell_val = clicked_cell
            preview = cell_val if len(cell_val) <= 36 else f"{cell_val[:33]}..."
            menu.add_command(
                label=f"📋  Copy {col_label} ({preview})",
                command=lambda v=cell_val: self._copy_to_clipboard(v),
            )
        menu.add_command(
            label="📋  Copy Row (Tab-Separated)",
            command=lambda m=dev.mac: self._copy_tree_rows(
                self.tree,
                DEVICE_TABLE_COLUMNS,
                [m],
                include_header=False,
                label_name="device row",
            ),
        )
        if dev.ip:
            menu.add_command(
                label=f"📋  Copy IP Address ({dev.ip})",
                command=lambda ip=dev.ip: self._copy_to_clipboard(ip),
            )
        menu.add_command(
            label=f"📋  Copy MAC Address ({dev.mac})",
            command=lambda m=dev.mac: self._copy_to_clipboard(m),
        )
        menu.add_command(
            label="📋  Copy All Visible Rows (with Headers)",
            command=lambda: self._copy_all_visible_rows(self.tree, "devices"),
        )
        menu.tk_popup(event.x_root, event.y_root)

    def _send_wol_to_device(self, dev: Device) -> None:
        subnet_hint = self.subnet_var.get().strip()
        self.status_var.set(f"⚡ Sending Wake-on-LAN packet to {dev.display_name}...")

        def worker() -> None:
            try:
                targets = send_wol_magic_packet(
                    mac=dev.mac,
                    ip_hint=dev.ip,
                    subnet_hint=subnet_hint,
                )
                self._run_on_ui(self._on_wol_success, dev.display_name, dev.mac, targets)
            except Exception as exc:
                self._run_on_ui(self._on_wol_error, dev.mac, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_wol_success(self, display_name: str, mac: str, targets: list[str]) -> None:
        targets_str = ", ".join(targets)
        self.status_var.set(
            f"⚡ Sent Wake-on-LAN packet to {display_name} [{mac}] via {targets_str}"
        )
        self.logger.info("Sent WoL packet to %s (%s) via %s", display_name, mac, targets_str)

    def _on_wol_error(self, mac: str, err_msg: str) -> None:
        self.status_var.set(f"Wake-on-LAN failed for {mac}: {err_msg}")
        self.logger.error("Wake-on-LAN failed for %s: %s", mac, err_msg)
        messagebox.showerror(
            "Wake-on-LAN Error",
            f"Failed to send Wake-on-LAN packet to {mac}:\n{err_msg}",
            parent=self.root,
        )

    # ------------------------------------------------------------------
    # CRUD & Alert Acknowledgement Actions (with Inline Validation)
    # ------------------------------------------------------------------

    def _prepare_new_device_form(self) -> None:
        self._switch_view("devices")
        self._selected_mac = None
        self.tree.selection_remove(self.tree.selection())
        self._clear_form_errors()
        self.edit_name_var.set("")
        self.edit_mac_var.set("")
        self.edit_vendor_var.set("—")
        self.edit_ip_var.set("")
        self.edit_hostname_var.set("—")
        self.edit_dhcp_var.set(self._t("inspector.dhcp_no"))
        self.edit_dhcp_label.configure(style="Card.TLabel")
        self.edit_location_var.set("")
        self.edit_notes_var.set("")
        self.edit_seen_in_var.set("—")
        self.edit_saved_var.set(True)
        self.edit_mobile_var.set(False)
        self._sync_location_entry_state()
        self._render_web_buttons(None)
        self.name_entry.focus_set()

    def _save_device_from_form(self) -> None:
        self._clear_form_errors()
        raw_mac = self.edit_mac_var.get().strip()
        name = self.edit_name_var.get().strip()
        ip = self.edit_ip_var.get().strip()
        is_mobile = self.edit_mobile_var.get()
        location = "" if is_mobile else self.edit_location_var.get().strip()
        notes = self.edit_notes_var.get().strip()
        saved = self.edit_saved_var.get()

        has_error = False
        if not name:
            self.name_error_var.set(self._t("err.name_required"))
            self.name_error_label.grid(row=1, column=1, columnspan=2, sticky=tk.W, pady=(0, 6))
            self.name_entry.focus_set()
            has_error = True

        if not is_valid_mac(raw_mac):
            self.mac_error_var.set(self._t("err.mac_invalid"))
            self.mac_error_label.grid(row=3, column=1, columnspan=2, sticky=tk.W, pady=(0, 6))
            if not has_error:
                self.mac_entry.focus_set()
            has_error = True

        if ip:
            try:
                ipaddress.IPv4Address(ip)
            except ValueError:
                self.ip_error_var.set(self._t("err.ip_invalid", ip=ip))
                self.ip_error_label.grid(row=6, column=1, columnspan=2, sticky=tk.W, pady=(0, 6))
                if not has_error:
                    self.ip_entry.focus_set()
                has_error = True

        if has_error:
            self.status_var.set(self._t("err.fix_fields"))
            return

        dev = self.db.upsert_manual_device(
            mac=raw_mac,
            name=name,
            ip=ip,
            notes=notes,
            saved=saved,
            location=location,
            is_mobile=is_mobile,
        )
        self._selected_mac = dev.mac
        self._refresh_device_table()
        self._refresh_history_table()
        self._populate_form(dev)
        self._render_web_buttons(dev)
        self.status_var.set(self._t("status.saved_device", name=dev.display_name, mac=dev.mac))

    def _delete_selected_device(self) -> None:
        raw_mac = self.edit_mac_var.get().strip()
        if not is_valid_mac(raw_mac):
            return
        norm_mac = normalize_mac(raw_mac)
        dev = self.db.devices.get(norm_mac)
        if dev is None:
            return
        if not messagebox.askyesno(
            self._t("dlg.delete_title"),
            self._t("dlg.delete_msg", name=dev.display_name, mac=norm_mac),
            parent=self.root,
        ):
            return
        self.db.delete_device(norm_mac)
        self._selected_mac = None
        self._prepare_new_device_form()
        self._refresh_device_table()
        self._refresh_history_table()
        self.status_var.set(self._t("status.deleted_device", mac=norm_mac))

    def _acknowledge_selected(self) -> None:
        if not self._selected_mac:
            return
        self.db.acknowledge_device_change(self._selected_mac)
        self._refresh_device_table()

    def _acknowledge_all(self) -> None:
        self.db.acknowledge_all_changes()
        self._refresh_device_table()
        self.status_var.set(self._t("status.ack_all"))

    def _clear_history(self) -> None:
        if not messagebox.askyesno(
            self._t("dlg.clear_hist_title"),
            self._t("dlg.clear_hist_msg"),
            parent=self.root,
        ):
            return
        self.db.clear_history()
        self._refresh_history_table()

    def _export_devices_dialog(self) -> None:
        if not self.db.devices:
            messagebox.showinfo(
                "No Devices",
                "There are currently no devices to export.",
                parent=self.root,
            )
            return

        has_unsaved = any(not d.saved for d in self.db.devices.values())
        has_saved = any(d.saved for d in self.db.devices.values())
        saved_only = False
        if has_saved and has_unsaved:
            ans = messagebox.askyesnocancel(
                "Export Scope",
                "Export ONLY devices marked as Saved in Database?\n\n"
                "• Yes = Export only Saved devices\n"
                "• No = Export all devices (Saved + Discovered)\n"
                "• Cancel = Abort export",
                parent=self.root,
            )
            if ans is None:
                return
            saved_only = bool(ans)

        initial_dir = self.db.settings.last_export_dir
        if not initial_dir or not Path(initial_dir).is_dir():
            initial_dir = None
        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Basic Device Data",
            initialdir=initial_dir,
            defaultextension=".csv",
            initialfile="devices_export.csv",
            filetypes=[
                ("CSV File (*.csv)", "*.csv"),
                ("JSON File (*.json)", "*.json"),
            ],
        )
        if not file_path:
            return

        self.db.settings.last_export_dir = str(Path(file_path).parent)
        self.db.save()

        try:
            count = self.db.export_basic_devices(file_path, saved_only=saved_only)
            self.status_var.set(f"📤 Exported {count} device(s) to {file_path}")
            messagebox.showinfo(
                "Export Successful",
                f"Exported {count} device(s) to:\n{file_path}",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Export Error",
                f"Failed to export devices:\n{exc}",
                parent=self.root,
            )

    def _import_devices_dialog(self) -> None:
        initial_dir = self.db.settings.last_import_dir
        if not initial_dir or not Path(initial_dir).is_dir():
            initial_dir = None
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title="Import Basic Device Data",
            initialdir=initial_dir,
            filetypes=[
                ("Supported Files (*.csv;*.json)", "*.csv *.json"),
                ("CSV File (*.csv)", "*.csv"),
                ("JSON File (*.json)", "*.json"),
                ("All Files (*.*)", "*.*"),
            ],
        )
        if not file_path:
            return

        self.db.settings.last_import_dir = str(Path(file_path).parent)
        self.db.save()

        try:
            added, updated = self.db.import_basic_devices(file_path)
            self._refresh_device_table()
            self._refresh_history_table()
            if self._selected_mac and self._selected_mac in self.db.devices:
                dev = self.db.devices[self._selected_mac]
                self._populate_form(dev)
                self._render_web_buttons(dev)
            self.status_var.set(
                f"📥 Imported devices: {added} added, {updated} updated."
            )
            messagebox.showinfo(
                "Import Complete",
                f"Successfully imported device data:\n\n"
                f"• Added: {added} new device(s)\n"
                f"• Updated: {updated} existing device(s)",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Import Error",
                f"Failed to import devices from {file_path}:\n{exc}",
                parent=self.root,
            )

    # ------------------------------------------------------------------
    # Network Scanning & Background Monitoring (Non-Blocking + Cancellable)
    # ------------------------------------------------------------------

    def _detect_subnet_mismatch(
        self, target_net: ipaddress.IPv4Network
    ) -> tuple[bool, str]:
        """Return (True, existing_subnets_summary) if scanning `target_net` would mix
        a completely different subnet into a populated non-Temporary environment."""
        if self.db.temporary:
            return (False, "")
        existing_ips: list[ipaddress.IPv4Address] = []
        for dev in self.db.devices.values():
            if not dev.ip:
                continue
            try:
                existing_ips.append(ipaddress.IPv4Address(dev.ip))
            except ipaddress.AddressValueError:
                continue
        if not existing_ips:
            return (False, "")
        if any(ip in target_net for ip in existing_ips):
            return (False, "")

        # Collect distinct /24 summaries of existing devices for a clear warning
        existing_nets = sorted(
            {str(ipaddress.IPv4Network(f"{ip}/24", strict=False)) for ip in existing_ips}
        )
        summary = ", ".join(existing_nets[:3])
        if len(existing_nets) > 3:
            summary += f" (+{len(existing_nets) - 3} more)"
        return (True, summary)

    def start_network_scan(self, is_auto: bool = False) -> None:
        if self._is_scanning:
            return
        self._clear_subnet_error()
        subnet = self.subnet_var.get().strip()
        target_net: ipaddress.IPv4Network | None = None
        if subnet:
            try:
                target_net = ipaddress.IPv4Network(subnet, strict=False)
            except ValueError:
                self.subnet_error_var.set("Invalid IPv4 CIDR (e.g. 192.168.1.0/24).")
                self.subnet_error_label.grid(row=1, column=1, sticky="e", pady=(2, 0))
                self.subnet_entry.focus_set()
                self.status_var.set(f"Invalid subnet: '{subnet}'")
                return

        if target_net is not None:
            is_mismatch, existing_summary = self._detect_subnet_mismatch(target_net)
            if is_mismatch:
                if is_auto:
                    self.status_var.set(
                        self._t(
                            "status.autoscan_skipped",
                            subnet=subnet,
                            env=self._active_environment,
                            existing=existing_summary,
                        )
                    )
                    return
                matched_env = find_environment_for_subnet(
                    str(target_net),
                    base_dir=self._env_base_dir,
                    exclude_env=self._active_environment,
                )
                tip = (
                    self._t("dlg.mismatch_tip", subnet=subnet, env=matched_env)
                    if matched_env
                    else ""
                )
                choice = messagebox.askyesnocancel(
                    self._t("dlg.mismatch_title"),
                    self._t(
                        "dlg.mismatch_msg",
                        subnet=subnet,
                        active=self._active_environment,
                        existing=existing_summary,
                        tip=tip,
                    ),
                    icon="warning",
                    parent=self.root,
                )
                if choice is None:
                    self.status_var.set(self._t("status.scan_cancelled"))
                    return
                if choice is True:
                    self._switch_environment("Temporary")
                    self.subnet_var.set(subnet)

        self.db.settings.subnet = subnet
        self.db.save()

        self._is_scanning = True
        self._cancel_scan = False
        self.scan_btn.configure(state=tk.DISABLED, text=self._t("devices.scanning"))
        self.progress_bar.configure(mode="determinate")
        self.progress_var.set(0.02)
        self.cancel_scan_btn.configure(state=tk.NORMAL)
        self.cancel_scan_btn.pack(side=tk.LEFT, padx=(0, 8))

        ports = list(self.db.settings.ports)
        known_ips = [d.ip for d in self.db.devices.values() if d.ip]
        self.logger.info("Starting network scan on subnet=%s (%d ports)", subnet or "auto", len(ports))

        threading.Thread(
            target=self._scan_worker,
            args=(subnet, ports, known_ips),
            daemon=True,
        ).start()

    def _cancel_running_scan(self) -> None:
        if self._is_scanning:
            self._cancel_scan = True
            self.cancel_scan_btn.configure(state=tk.DISABLED)
            self.status_var.set(self._t("status.cancelling_scan"))
            self.logger.info("User requested scan cancellation.")
        elif self._is_rescanning:
            self._cancel_rescan = True
            self.cancel_scan_btn.configure(state=tk.DISABLED)
            self.status_var.set(self._t("status.cancelling_rescan"))
            self.logger.info("User requested device rescan cancellation.")

    def _scan_worker(
        self, subnet: str, ports: list[int], known_ips: list[str]
    ) -> None:
        def on_progress(msg: str, frac: float) -> None:
            self._run_on_ui(self._update_scan_progress, msg, frac)

        try:
            results = scan_network(
                subnet_str=subnet,
                ports=ports,
                known_ips=known_ips,
                progress_callback=on_progress,
                cancel_check=lambda: self._cancel_scan,
            )
            self._run_on_ui(self._on_scan_complete, results, self._cancel_scan)
        except Exception as exc:
            self._run_on_ui(self._on_scan_error, str(exc))

    def _update_scan_progress(self, msg: str, frac: float) -> None:
        if self._cancel_scan:
            return
        self.status_var.set(localize_scan_progress(msg, self._lang))
        self.progress_var.set(max(0.0, min(1.0, frac)))

    def _reset_scan_ui(self) -> None:
        self._is_scanning = False
        self.scan_btn.configure(state=tk.NORMAL, text=self._t("devices.scan_network"))
        self.cancel_scan_btn.pack_forget()

    def _on_scan_complete(self, results: list[dict], was_cancelled: bool = False) -> None:
        self._reset_scan_ui()
        if was_cancelled:
            self.progress_var.set(0.0)
            self.status_var.set(self._t("status.scan_cancelled"))
            self.logger.info("Network scan cancelled.")
            return

        self.progress_var.set(1.0)
        new_events = self.db.apply_scan_results(results)
        self._refresh_device_table()
        self._refresh_history_table()

        if self._selected_mac and self._selected_mac in self.db.devices:
            dev = self.db.devices[self._selected_mac]
            self._populate_form(dev)
            self._render_web_buttons(dev)

        if new_events:
            self.status_var.set(
                self._t("status.scan_done_changes", online=len(results), changes=len(new_events))
            )
            self.logger.info(
                "Scan complete: %d online, %d change(s)", len(results), len(new_events)
            )
            self._notify_changes(new_events)
        else:
            self.status_var.set(
                self._t("status.scan_done_none", online=len(results))
            )
            self.logger.info("Scan complete: %d online, 0 changes", len(results))

    def _on_scan_error(self, err_msg: str) -> None:
        self._reset_scan_ui()
        self.progress_var.set(0.0)
        self.status_var.set(self._t("status.scan_failed", err=err_msg))
        self.logger.error("Network scan failed: %s", err_msg)

    def _rescan_selected_device(self) -> None:
        if not self._selected_mac or self._is_scanning or self._is_rescanning:
            return
        dev = self.db.devices.get(self._selected_mac)
        if dev is None or not dev.ip:
            self.status_var.set(
                "Selected device has no known IP yet. Run a full network scan first."
            )
            return

        ip = dev.ip
        mac = dev.mac
        ports = list(self.db.settings.ports)
        self._is_rescanning = True
        self._cancel_rescan = False
        self.rescan_btn.configure(state=tk.DISABLED, text=self._t("inspector.rescanning"))
        self.progress_bar.configure(mode="determinate")
        self.progress_var.set(0.2)
        self.cancel_scan_btn.configure(state=tk.NORMAL)
        self.cancel_scan_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.status_var.set(self._t("status.rescanning", name=dev.display_name, ip=ip))

        def worker() -> None:
            try:
                alive = _ping_host(ip, timeout_ms=400)
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                self._run_on_ui(self.progress_var.set, 0.55)
                open_ports = scan_device_ports(ip, ports, timeout=0.35)
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                self._run_on_ui(self.progress_var.set, 0.85)
                dhcp_servers = detect_dhcp_servers(local_ip=self.local_ip)
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                is_online = alive or bool(open_ports)
                is_dhcp = ip in dhcp_servers
                self._run_on_ui(
                    self._on_single_rescan_done,
                    mac,
                    ip,
                    is_online,
                    open_ports,
                    is_dhcp,
                )
            except Exception as exc:
                self._run_on_ui(self._on_single_rescan_error, ip, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_rescan_ui(self) -> None:
        self._is_rescanning = False
        self.rescan_btn.configure(state=tk.NORMAL, text=self._t("inspector.rescan"))
        self.progress_var.set(0.0)
        if not self._is_scanning:
            self.cancel_scan_btn.pack_forget()

    def _on_single_rescan_cancelled(self, ip: str) -> None:
        self._finish_rescan_ui()
        self.status_var.set(self._t("status.rescan_cancelled", ip=ip))
        self.logger.info("Rescan cancelled for %s.", ip)

    def _on_single_rescan_error(self, ip: str, err_msg: str) -> None:
        self._finish_rescan_ui()
        self.status_var.set(self._t("status.rescan_failed", ip=ip, err=err_msg))
        self.logger.error("Rescan failed for %s: %s", ip, err_msg)

    def _on_single_rescan_done(
        self,
        mac: str,
        ip: str,
        is_online: bool,
        open_ports: list[int],
        is_dhcp: bool = False,
    ) -> None:
        self._finish_rescan_ui()
        dev = self.db.devices.get(mac)
        if dev is None:
            return

        events = self.db.apply_single_device_rescan(
            mac=mac,
            ip=ip,
            is_online=is_online,
            open_ports=open_ports,
            is_dhcp_server=is_dhcp,
        )
        self._refresh_device_table()
        if events:
            self._refresh_history_table()
        updated = self.db.devices.get(mac)
        if updated and self._selected_mac == mac:
            if events:
                self._populate_form(updated)
            self._render_web_buttons(updated)
        ports_str = ", ".join(map(str, open_ports)) if open_ports else "—"
        self.status_var.set(
            self._t(
                "status.rescan_done",
                ip=ip,
                state=self._t("val.online") if is_online else self._t("val.offline"),
                ports=ports_str,
            )
        )
        if events:
            self._notify_changes(events)

    # ------------------------------------------------------------------
    # Settings, Ports & Toast Notifications
    # ------------------------------------------------------------------

    def _notify_changes(self, events: list[ChangeEvent]) -> None:
        if not self.db.settings.toast_notifications or not events:
            return
        if len(events) == 1:
            evt = events[0]
            send_windows_toast(
                title=f"Device Parameter Change: {evt.change_type}",
                message=evt.description,
            )
        else:
            preview = "; ".join(e.description for e in events[:3])
            if len(events) > 3:
                preview += f" (+{len(events) - 3} more)"
            send_windows_toast(
                title=f"Device Monitor: {len(events)} Changes Detected",
                message=preview,
            )

    def _test_toast(self) -> None:
        send_windows_toast(
            title="Network Device Monitor",
            message="Windows 11 Toast notifications are active and working!",
        )
        self.status_var.set("Sent test Windows 11 Toast notification.")

    def _apply_ports_from_settings(self) -> None:
        raw = self.ports_var.get()
        parsed: list[int] = []
        invalid_tokens: list[str] = []
        for part in raw.replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            try:
                val = int(part)
                if 1 <= val <= 65535:
                    parsed.append(val)
                else:
                    invalid_tokens.append(part)
            except ValueError:
                invalid_tokens.append(part)

        if invalid_tokens:
            self.ports_error_var.set(
                f"Invalid port(s): {', '.join(invalid_tokens[:5])} (must be 1-65535)."
            )
            return
        if not parsed:
            self.ports_error_var.set("Enter at least one valid TCP port (1-65535).")
            return

        self.ports_error_var.set("")
        self.db.settings.ports = sorted(set(parsed))
        self.ports_var.set(", ".join(map(str, self.db.settings.ports)))
        self.db.save()
        self.status_var.set(
            f"Updated scanned ports ({len(self.db.settings.ports)} ports)."
        )

    def _open_ports_dialog(self) -> None:
        current_str = ", ".join(map(str, self.db.settings.ports))
        res = simpledialog.askstring(
            "Configure Scanned TCP Ports",
            "Enter comma-separated TCP ports to scan on each device\n"
            "(e.g. 80, 443, 8080, 8443, 5000, 5001, 8000, 8888, 9000, 3000, 22, 3389):",
            initialvalue=current_str,
            parent=self.root,
        )
        if res is None:
            return
        self.ports_var.set(res)
        self._apply_ports_from_settings()

    def _sync_settings_from_ui(self) -> None:
        self.db.settings.auto_scan_enabled = self.auto_scan_var.get()
        self.db.settings.toast_notifications = self.toast_var.get()
        self.db.settings.scan_interval_sec = INTERVAL_OPTIONS.get(
            self.interval_var.get(), 300
        )
        self.db.settings.subnet = self.subnet_var.get().strip()
        self.db.settings.search_query = self.search_var.get()
        self.db.settings.filter_saved_only = self.filter_saved_var.get()
        self.db.settings.filter_online_only = self.filter_online_var.get()
        self.db.settings.filter_changed_only = self.filter_changed_var.get()
        self.db.settings.sort_col = self._sort_col
        self.db.settings.sort_desc = self._sort_desc
        self.db.settings.selected_mac = self._selected_mac or ""
        self.db.settings.nav_collapsed = self._nav_collapsed
        self.db.settings.hidden_columns = [
            c for c, _, _ in DEVICE_TABLE_COLUMNS if not self._column_vars[c].get()
        ]
        self.db.settings.history_search_query = self.hist_search_var.get()
        self.db.settings.history_type_filter = self.hist_type_var.get() or "ALL"
        self.db.settings.history_sort_col = self._hist_sort_col
        self.db.settings.history_sort_desc = self._hist_sort_desc
        self.db.settings.history_hidden_columns = [
            c for c, _, _ in HISTORY_TABLE_COLUMNS if not self._hist_column_vars[c].get()
        ]
        if hasattr(self, "env_var"):
            self.db.settings.environment = normalize_environment(self.env_var.get())
        if hasattr(self, "theme_var"):
            mode = (self.theme_var.get() or "System").strip()
            self.db.settings.theme_mode = mode if mode in THEME_MODES else "System"
        if hasattr(self, "lang_var"):
            self.db.settings.language = normalize_language_mode(self.lang_var.get())
        try:
            is_zoomed = self.root.state() == "zoomed"
            self.db.settings.window_maximized = bool(is_zoomed)
            if not is_zoomed:
                self.db.settings.window_geometry = self.root.geometry()
        except Exception:
            pass

    def _on_settings_changed(self) -> None:
        self._sync_settings_from_ui()
        self.db.save()
        self._schedule_auto_scan_if_enabled()

    def _schedule_auto_scan_if_enabled(self) -> None:
        if self._auto_scan_after_id is not None:
            try:
                self.root.after_cancel(self._auto_scan_after_id)
            except Exception:
                pass
            self._auto_scan_after_id = None

        if self.db.settings.auto_scan_enabled:
            ms = max(15, self.db.settings.scan_interval_sec) * 1000
            self._auto_scan_after_id = self.root.after(ms, self._auto_scan_tick)

    def _auto_scan_tick(self) -> None:
        self._auto_scan_after_id = None
        if self.db.settings.auto_scan_enabled and not self._is_scanning:
            self.start_network_scan(is_auto=True)
        self._schedule_auto_scan_if_enabled()

    @staticmethod
    def _sec_to_interval_label(sec: int) -> str:
        for label, val in INTERVAL_OPTIONS.items():
            if val == sec:
                return label
        return "5 min"

    def _copy_to_clipboard(self, text: str) -> None:
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status_var.set(f"Copied '{text}' to clipboard.")

    def _on_close(self) -> None:
        self._closed = True
        self._cancel_scan = True
        self._cancel_rescan = True
        if self.db.temporary:
            self.db.devices.clear()
            self.db.history.clear()
        else:
            self._sync_settings_from_ui()
            self.db.save()
        self.root.destroy()


def run_app() -> None:
    """Entry point to launch the Windows 11 Network Device Monitor GUI."""
    enable_high_dpi()
    root = tk.Tk()
    DeviceMonitorApp(root)
    root.mainloop()

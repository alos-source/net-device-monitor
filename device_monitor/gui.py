"""Windows 11 Desktop GUI for Network Device Monitor."""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import webbrowser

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
    detect_default_gateway_mac,
    detect_local_ip_and_subnet,
    get_ipconfig_dhcp_servers,
    list_local_ipv4_adapters,
    ping_host_with_latency,
    probe_http_title,
    resolve_hostname,
    scan_device_ports,
    scan_network,
    send_wol_magic_packet,
)
from .theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    NAV_WIDTH_COLLAPSED,
    NAV_WIDTH_EXPANDED,
    STATUS_BAR_HEIGHT,
    THEME_MODES,
    ThemeMixin,
    apply_windows_titlebar_theme,
    detect_windows_dark_mode,
    enable_high_dpi,
)
from .vendors import is_randomized_mac
from .views import (
    AboutViewMixin,
    DEVICE_TABLE_COLUMNS,
    DevicesViewMixin,
    HISTORY_TABLE_COLUMNS,
    HISTORY_TYPE_FILTERS,
    HistoryViewMixin,
    INTERVAL_OPTIONS,
    SettingsViewMixin,
)

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("devices", "⊞", "Devices"),
    ("history", "◷", "History"),
    ("settings", "⚙", "Settings"),
    ("about", "ⓘ", "About"),
]


class DeviceMonitorApp(
    ThemeMixin,
    DevicesViewMixin,
    HistoryViewMixin,
    SettingsViewMixin,
    AboutViewMixin,
):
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
        self.root.minsize(820, 600)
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
        self._nav_user_collapsed: bool = self._nav_collapsed
        self._nav_auto_collapsed: bool = False
        self._inspector_visible: bool = bool(self.db.settings.inspector_visible)
        self._compact_layout: bool = False
        self._ultra_compact_layout: bool = False
        self._active_view: str = "devices"

        self.local_ip: str = ""
        self.default_subnet: str = self.db.settings.subnet
        self._current_gateway_mac: str = ""
        self._last_auto_subnet: str = ""
        self._last_net_refresh: float = 0.0
        self._net_detect_running: bool = False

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
        self.root.bind("<Configure>", self._on_root_configure)
        self.root.bind("<FocusIn>", self._on_root_focus_in)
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
        self._attach_tooltip(self.nav_toggle_btn, lambda: self._t("tip.nav_toggle"))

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
            self._attach_tooltip(
                btn,
                lambda k=key, n=idx: f"{self._t(f'nav.{k}')} (Ctrl+{n})",
            )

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
        canvas_bg = self._inspector_canvas_bg()
        for attr in ("inspector_canvas", "settings_canvas", "about_canvas"):
            canvas = getattr(self, attr, None)
            if canvas is not None and canvas.winfo_exists():
                canvas.configure(bg=canvas_bg)
        self._update_kpi_tile_styles(force=True)
        if hasattr(self, "_refresh_devices_empty_theme"):
            self._refresh_devices_empty_theme()
        if hasattr(self, "_refresh_history_empty_theme"):
            self._refresh_history_empty_theme()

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
            self._apply_devices_responsive_layout(
                self._compact_layout, self._ultra_compact_layout
            )
            self._apply_settings_responsive_layout(self._compact_layout)
            self._apply_about_responsive_layout(self._compact_layout)
            self._apply_history_responsive_layout(self._compact_layout)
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

    def _apply_nav_collapsed_visuals(self) -> None:
        self.nav_outer.configure(width=self._nav_pixel_width())
        self.nav_toggle_btn.grid_configure(
            sticky="ew" if self._nav_collapsed else "w"
        )
        self._update_nav_visuals()

    def _toggle_navigation(self) -> None:
        self._nav_collapsed = not self._nav_collapsed
        self._nav_user_collapsed = self._nav_collapsed
        self._nav_auto_collapsed = False
        self._apply_nav_collapsed_visuals()
        self.db.settings.nav_collapsed = self._nav_collapsed
        self.db.save()

    def _on_root_configure(self, event: tk.Event) -> None:
        if event.widget is not self.root:
            return
        width = getattr(event, "width", 0)
        if width < 100:
            return
        self._apply_responsive_layout(width)

    def _apply_responsive_layout(self, pixel_width: int) -> None:
        logical_w = pixel_width / self._dpi_scale()

        # 1. Auto-collapse left navigation rail below 1100 logical px (without losing user pref)
        if logical_w < 1100 and not self._nav_collapsed:
            self._nav_collapsed = True
            self._nav_auto_collapsed = True
            self._apply_nav_collapsed_visuals()
        elif logical_w >= 1100 and self._nav_auto_collapsed and not self._nav_user_collapsed:
            self._nav_collapsed = False
            self._nav_auto_collapsed = False
            self._apply_nav_collapsed_visuals()

        # 2. Compact (< 980: vertical workspace stacking + tighter controls)
        #    and ultra-compact (< 760: wrap header/filter/KPI bars onto 2 rows)
        compact = logical_w < 980
        ultra_compact = logical_w < 760
        if compact != self._compact_layout or ultra_compact != self._ultra_compact_layout:
            self._compact_layout = compact
            self._ultra_compact_layout = ultra_compact
            self._apply_devices_responsive_layout(compact, ultra_compact)
            self._apply_settings_responsive_layout(compact)
            self._apply_about_responsive_layout(compact)
            self._apply_history_responsive_layout(compact)

    def _switch_view(self, view_key: str) -> None:
        if view_key not in self._views:
            return
        self._active_view = view_key
        self._views[view_key].tkraise()
        self._update_nav_visuals()

    # ------------------------------------------------------------------
    # View 1: Devices (Table + Inspector + Quick Web Access)
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # View 2: Parameter Change History & Alerts Log
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # View 3: Settings (Scan, Ports, Auto-Scan, Notifications, Import/Export)
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # View 4: About & System Info (Traceability)
    # ------------------------------------------------------------------


    def _bind_keyboard_shortcuts(self) -> None:
        self.root.bind("<F5>", self._shortcut_scan)
        self.root.bind("<Shift-F5>", self._shortcut_rescan)
        self.root.bind("<Control-f>", self._shortcut_focus_filter)
        self.root.bind("<Control-F>", self._shortcut_focus_filter)
        self.root.bind("<Control-n>", self._shortcut_new_device)
        self.root.bind("<Control-N>", self._shortcut_new_device)
        self.root.bind("<Control-s>", self._shortcut_save_device)
        self.root.bind("<Control-S>", self._shortcut_save_device)
        self.root.bind("<Control-d>", self._shortcut_toggle_inspector)
        self.root.bind("<Control-D>", self._shortcut_toggle_inspector)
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

    def _shortcut_toggle_inspector(self, _event: object = None) -> str:
        if self._active_view == "devices":
            self._toggle_inspector()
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
            self.db.settings.nav_collapsed = self._nav_user_collapsed
            self.db.settings.inspector_visible = self._inspector_visible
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
        if hasattr(self, "extended_discovery_var"):
            self.extended_discovery_var.set(s.extended_discovery)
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
        self._column_order = self._normalize_column_order(
            s.column_order, DEVICE_TABLE_COLUMNS
        )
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
        self._hist_column_order = self._normalize_column_order(
            s.history_column_order, HISTORY_TABLE_COLUMNS
        )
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
            if hasattr(self, "edit_latency_var"):
                self.edit_latency_var.set("—")
                self.edit_latency_label.configure(style="CardMuted.TLabel")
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


    # ------------------------------------------------------------------
    # Non-Blocking Startup Network Detection
    # ------------------------------------------------------------------

    def _on_root_focus_in(self, event: tk.Event) -> None:
        if event.widget is not self.root or self._closed:
            return
        if time.monotonic() - self._last_net_refresh >= 5.0:
            self._detect_local_network_async(silent_if_unchanged=True)

    def _on_subnet_dropdown_open(self) -> None:
        if self._closed:
            return
        if time.monotonic() - self._last_net_refresh >= 2.0:
            self._detect_local_network_async(silent_if_unchanged=True)

    def _detect_local_network_async(self, silent_if_unchanged: bool = False) -> None:
        if self._net_detect_running:
            return
        self._net_detect_running = True
        self._last_net_refresh = time.monotonic()

        def worker() -> None:
            try:
                local_ip, auto_subnet = detect_local_ip_and_subnet()
                adapters = list_local_ipv4_adapters()
                subnets: list[str] = []
                for adapter in adapters:
                    s = adapter.get("subnet", "").strip()
                    if s and s not in subnets:
                        subnets.append(s)
                if auto_subnet and auto_subnet not in subnets:
                    subnets.insert(0, auto_subnet)
                target_net: ipaddress.IPv4Network | None = None
                if auto_subnet:
                    try:
                        target_net = ipaddress.IPv4Network(auto_subnet, strict=False)
                    except ValueError:
                        target_net = None
                _gw_ip, gw_mac = detect_default_gateway_mac(
                    adapters=adapters, target_network=target_net
                )
                self._run_on_ui(
                    self._on_local_network_detected,
                    local_ip,
                    auto_subnet,
                    subnets,
                    silent_if_unchanged,
                    gw_mac,
                )
            finally:
                self._net_detect_running = False

        threading.Thread(target=worker, daemon=True).start()

    def _on_local_network_detected(
        self,
        local_ip: str,
        auto_subnet: str,
        detected_subnets: list[str] | None = None,
        silent_if_unchanged: bool = False,
        gateway_mac: str = "",
    ) -> None:
        prev_local_ip = self.local_ip
        prev_auto_subnet = self._last_auto_subnet
        prev_gw_mac = self._current_gateway_mac
        norm_gw = normalize_mac(gateway_mac) if is_valid_mac(gateway_mac) else ""
        network_changed = (
            bool(local_ip and local_ip != prev_local_ip)
            or bool(auto_subnet and auto_subnet != prev_auto_subnet)
            or bool(norm_gw and norm_gw != prev_gw_mac)
        )

        self.local_ip = local_ip
        if norm_gw:
            self._current_gateway_mac = norm_gw
        if auto_subnet:
            self._last_auto_subnet = auto_subnet
        if not self.default_subnet:
            self.default_subnet = auto_subnet

        current = self.subnet_var.get().strip()
        if auto_subnet and (
            not current
            or (
                network_changed
                and (
                    self.db.temporary
                    or not self.db.devices
                    or (prev_auto_subnet and current == prev_auto_subnet)
                )
            )
        ):
            self.subnet_var.set(auto_subnet)
            current = auto_subnet

        if detected_subnets:
            options = list(detected_subnets)
            if current and current not in options:
                options.insert(0, current)
            self.subnet_entry.configure(values=options)

        if (
            not self._is_scanning
            and not self._is_rescanning
            and (not silent_if_unchanged or network_changed)
        ):
            matched_env = (
                None
                if self.db.temporary
                else find_environment_for_subnet(
                    auto_subnet,
                    base_dir=self._env_base_dir,
                    exclude_env=self._active_environment,
                    gateway_mac=self._current_gateway_mac,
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


    @staticmethod
    def _normalize_column_order(
        saved_order: list[str], columns_meta: list[tuple[str, str, int]]
    ) -> list[str]:
        default_cols = [col for col, _, _ in columns_meta]
        valid = set(default_cols)
        result: list[str] = []
        for col in saved_order or []:
            if col in valid and col not in result:
                result.append(col)
        for col in default_cols:
            if col not in result:
                result.append(col)
        return result

    def _attach_column_drag_reorder(
        self,
        tree: ttk.Treeview,
        move_callback,
        suppress_attr: str,
    ) -> None:
        """Enable drag-and-drop column heading reordering without interfering with sort or resize."""
        state: dict[str, object] = {
            "src_col": None,
            "start_x": 0,
            "dragging": False,
        }

        def _col_id_at_x(x: int) -> str | None:
            col_ref = tree.identify_column(x)
            if not col_ref or not col_ref.startswith("#"):
                return None
            try:
                vis_idx = int(col_ref[1:]) - 1
            except ValueError:
                return None
            raw_display = tree.cget("displaycolumns")
            if raw_display == ("#all",) or raw_display == "#all" or not raw_display:
                cols = list(tree.cget("columns"))
            else:
                cols = [str(c) for c in raw_display]
            if 0 <= vis_idx < len(cols):
                return str(cols[vis_idx])
            return None

        def on_press(event: tk.Event) -> None:
            if tree.identify_region(event.x, event.y) != "heading":
                state["src_col"] = None
                state["dragging"] = False
                return
            state["src_col"] = _col_id_at_x(event.x)
            state["start_x"] = event.x
            state["dragging"] = False

        def on_motion(event: tk.Event) -> None:
            if not state["src_col"]:
                return
            if not state["dragging"] and abs(event.x - int(state["start_x"])) > 8:  # type: ignore[arg-type]
                state["dragging"] = True
                try:
                    tree.configure(cursor="fleur")
                except Exception:
                    pass

        def on_release(event: tk.Event) -> None:
            src_col = state["src_col"]
            was_dragging = bool(state["dragging"])
            state["src_col"] = None
            state["dragging"] = False
            if was_dragging:
                try:
                    tree.configure(cursor="")
                except Exception:
                    pass
                dst_col = _col_id_at_x(event.x)
                if src_col and dst_col and src_col != dst_col:
                    setattr(self, suppress_attr, True)
                    move_callback(str(src_col), str(dst_col))

        tree.bind("<ButtonPress-1>", on_press, add="+")
        tree.bind("<B1-Motion>", on_motion, add="+")
        tree.bind("<ButtonRelease-1>", on_release, add="+")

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


    # ------------------------------------------------------------------
    # Device Selection & Web-Management Actions
    # ------------------------------------------------------------------


    # ------------------------------------------------------------------
    # CRUD & Alert Acknowledgement Actions (with Inline Validation)
    # ------------------------------------------------------------------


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

        # Catch identical-subnet collision across different physical routers via Default Gateway MAC
        saved_gw = (self.db.settings.gateway_mac or "").strip().upper()
        cur_gw = (self._current_gateway_mac or "").strip().upper()
        if saved_gw and cur_gw and saved_gw != cur_gw:
            return (True, f"Router {saved_gw}")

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
                self.subnet_error_label.grid(
                    row=2,
                    column=0,
                    columnspan=2,
                    sticky="w" if self._compact_layout else "e",
                    pady=(2, 0),
                )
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
                    gateway_mac=self._current_gateway_mac,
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
        if (not self.db.temporary) and self._current_gateway_mac:
            self.db.settings.gateway_mac = self._current_gateway_mac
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
        extended_discovery = bool(self.db.settings.extended_discovery)
        self.logger.info(
            "Starting network scan on subnet=%s (%d ports, extended_discovery=%s)",
            subnet or "auto",
            len(ports),
            extended_discovery,
        )

        threading.Thread(
            target=self._scan_worker,
            args=(subnet, ports, known_ips, extended_discovery),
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
        self,
        subnet: str,
        ports: list[int],
        known_ips: list[str],
        extended_discovery: bool = True,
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
                extended_discovery=extended_discovery,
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
        extended_discovery = bool(self.db.settings.extended_discovery)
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
                alive, latency_ms = ping_host_with_latency(ip, timeout_ms=400)
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                self._run_on_ui(self.progress_var.set, 0.55)
                open_ports = scan_device_ports(ip, ports, timeout=0.35)
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                self._run_on_ui(self.progress_var.set, 0.85)
                dhcp_servers = get_ipconfig_dhcp_servers()
                if self._cancel_rescan:
                    self._run_on_ui(self._on_single_rescan_cancelled, ip)
                    return
                is_online = alive or bool(open_ports)
                is_dhcp = ip in dhcp_servers
                hostname = (
                    resolve_hostname(ip, use_netbios=extended_discovery) if is_online else ""
                )
                device_info = (
                    probe_http_title(ip, open_ports, timeout=0.45)
                    if (is_online and extended_discovery and open_ports)
                    else ""
                )
                self._run_on_ui(
                    self._on_single_rescan_done,
                    mac,
                    ip,
                    is_online,
                    open_ports,
                    is_dhcp,
                    latency_ms,
                    hostname,
                    device_info,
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
        latency_ms: float | None = None,
        hostname: str = "",
        device_info: str = "",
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
            latency_ms=latency_ms,
            hostname=hostname,
            device_info=device_info,
        )
        self._refresh_device_table()
        if events:
            self._refresh_history_table()
        updated = self.db.devices.get(mac)
        if updated and self._selected_mac == mac:
            if events:
                self._populate_form(updated)
            else:
                self._update_latency_display(updated.latency_ms if updated.online else None)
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


    def _sync_settings_from_ui(self) -> None:
        self.db.settings.auto_scan_enabled = self.auto_scan_var.get()
        if hasattr(self, "extended_discovery_var"):
            self.db.settings.extended_discovery = self.extended_discovery_var.get()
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
        self.db.settings.nav_collapsed = self._nav_user_collapsed
        self.db.settings.inspector_visible = self._inspector_visible
        self.db.settings.hidden_columns = [
            c for c, _, _ in DEVICE_TABLE_COLUMNS if not self._column_vars[c].get()
        ]
        if hasattr(self, "_column_order"):
            self.db.settings.column_order = list(self._column_order)
        self.db.settings.history_search_query = self.hist_search_var.get()
        self.db.settings.history_type_filter = self.hist_type_var.get() or "ALL"
        self.db.settings.history_sort_col = self._hist_sort_col
        self.db.settings.history_sort_desc = self._hist_sort_desc
        self.db.settings.history_hidden_columns = [
            c for c, _, _ in HISTORY_TABLE_COLUMNS if not self._hist_column_vars[c].get()
        ]
        if hasattr(self, "_hist_column_order"):
            self.db.settings.history_column_order = list(self._hist_column_order)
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

    def _flash_copy_button(
        self, button: ttk.Button | None, default_text: str = ""
    ) -> None:
        if button is None:
            return
        try:
            if not button.winfo_exists():
                return
            restore_text = default_text or str(button.cget("text"))
            prev_after = getattr(button, "_copy_flash_after", None)
            if prev_after is not None:
                try:
                    self.root.after_cancel(prev_after)
                except Exception:
                    pass
                restore_text = getattr(button, "_copy_flash_restore", restore_text)
            button._copy_flash_restore = restore_text  # type: ignore[attr-defined]
            button.configure(text=self._t("inspector.copied_btn"))

            def _restore() -> None:
                button._copy_flash_after = None  # type: ignore[attr-defined]
                try:
                    if button.winfo_exists():
                        button.configure(text=restore_text)
                except tk.TclError:
                    pass

            button._copy_flash_after = self.root.after(1200, _restore)  # type: ignore[attr-defined]
        except tk.TclError:
            pass

    def _copy_to_clipboard(
        self,
        text: str,
        feedback_btn: ttk.Button | None = None,
        default_label: str = "",
    ) -> None:
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._flash_copy_button(feedback_btn, default_label)
        self.status_var.set(self._t("status.copied_val", val=text))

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

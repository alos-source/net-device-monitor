"""Devices view: KPI tiles, device table, inspector form, Web & Port Access, and WoL."""

from __future__ import annotations

import ipaddress
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from ..database import get_device_environment_sightings
from ..i18n import localize_change_summary, localize_manufacturer
from ..models import RDP_PORTS, SSH_PORTS, Device, is_valid_mac, normalize_mac
from ..scanner import ping_host_with_latency, send_wol_magic_packet
from ..vendors import is_randomized_mac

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
    ("ping", "Ping", 72),
]


class DevicesViewMixin:
    """View mixin for the primary Devices table, inspector, and Web/Port Access cards."""

    def _build_devices_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.rowconfigure(3, weight=1)
        view.columnconfigure(0, weight=1)
        self._views["devices"] = view

        # Row 0: Clean Page Header (Title left, Subnet + Actions right-aligned; wraps on narrow windows)
        header = ttk.Frame(view)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)
        self._devices_header = header

        title_wrap = ttk.Frame(header)
        title_wrap.grid(row=0, column=0, sticky="w")
        self._devices_title_wrap = title_wrap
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
        self._devices_actions = actions

        ttk.Label(actions, text=self._t("devices.subnet")).pack(side=tk.LEFT, padx=(0, 6))
        self.subnet_var = tk.StringVar(value=self.default_subnet)
        self.subnet_var.trace_add("write", lambda *_: self._clear_subnet_error())
        self.subnet_entry = ttk.Combobox(
            actions,
            textvariable=self.subnet_var,
            values=[self.default_subnet] if self.default_subnet else [],
            width=19,
            font=self.font_mono,
            postcommand=self._on_subnet_dropdown_open,
        )
        self.subnet_entry.pack(side=tk.LEFT, padx=(0, 12))
        self.subnet_entry.bind("<Return>", lambda _e: self.start_network_scan())
        self.subnet_entry.bind("<<ComboboxSelected>>", lambda _e: self._clear_subnet_error())

        new_dev_btn = ttk.Button(
            actions,
            text=self._t("devices.new_device"),
            style="Secondary.TButton",
            command=self._prepare_new_device_form,
        )
        new_dev_btn.pack(side=tk.LEFT, padx=(0, 8))
        self._attach_tooltip(new_dev_btn, lambda: self._t("tip.new_device"))

        # Single Primary Action for the Devices view
        self.scan_btn = ttk.Button(
            actions,
            text=self._t("devices.scan_network"),
            width=16,
            style="Primary.TButton",
            command=self.start_network_scan,
        )
        self.scan_btn.pack(side=tk.LEFT)
        self._attach_tooltip(self.scan_btn, lambda: self._t("tip.scan"))

        # Inline subnet validation error (only visible when non-empty)
        self.subnet_error_var = tk.StringVar(value="")
        self.subnet_error_label = ttk.Label(
            header, textvariable=self.subnet_error_var, style="Error.TLabel"
        )

        # Row 1: Compact Clickable KPI Stat Cards + Clear Alerts
        overview_bar = ttk.Frame(view)
        overview_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        overview_bar.columnconfigure(0, weight=1)
        self._overview_bar = overview_bar

        kpi_strip = ttk.Frame(overview_bar)
        kpi_strip.grid(row=0, column=0, sticky="w")
        self._kpi_strip = kpi_strip

        self.summary_var = tk.StringVar(value="")
        self._build_kpi_tile(kpi_strip, "online", self._t("kpi.online"), clickable=True)
        self._build_kpi_tile(kpi_strip, "saved", self._t("kpi.saved"), clickable=True)
        self._build_kpi_tile(kpi_strip, "offline", self._t("kpi.offline"), clickable=False)
        self._build_kpi_tile(kpi_strip, "alerts", self._t("kpi.alerts"), clickable=True)
        self._build_kpi_tile(kpi_strip, "dhcp", self._t("kpi.dhcp"), clickable=False, min_width=138)

        self._clear_alerts_btn = ttk.Button(
            overview_bar,
            text=self._t("devices.clear_alerts"),
            style="Secondary.TButton",
            command=self._acknowledge_all,
        )
        self._clear_alerts_btn.grid(row=0, column=1, sticky="e")

        # Row 2: Filter & Table Controls Bar (wraps cleanly on narrow windows)
        filter_bar = ttk.Frame(view)
        filter_bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        filter_bar.columnconfigure(0, weight=1)
        self._filter_bar = filter_bar

        filter_primary = ttk.Frame(filter_bar)
        filter_primary.grid(row=0, column=0, sticky="w")
        self._filter_primary = filter_primary

        ttk.Label(filter_primary, text=self._t("devices.filter")).pack(side=tk.LEFT, padx=(0, 8))
        self.search_var = tk.StringVar(value=self.db.settings.search_query)
        self.search_var.trace_add("write", lambda *_: self._on_filter_changed())
        search_box = ttk.Frame(filter_primary)
        search_box.pack(side=tk.LEFT, padx=(0, 10))
        self.search_entry = ttk.Entry(search_box, textvariable=self.search_var, width=22)
        self.search_entry.pack(side=tk.LEFT)
        self._attach_tooltip(self.search_entry, lambda: self._t("tip.filter"))
        self.clear_search_btn = ttk.Button(
            search_box,
            text="✕",
            width=2,
            style="Secondary.TButton",
            command=lambda: self.search_var.set(""),
        )
        self._attach_tooltip(self.clear_search_btn, lambda: self._t("tip.clear_filter"))
        if self.search_var.get():
            self.clear_search_btn.pack(side=tk.LEFT, padx=(2, 0))

        self.filter_saved_var = tk.BooleanVar(value=self.db.settings.filter_saved_only)
        ttk.Checkbutton(
            filter_primary,
            text=self._t("devices.filter_saved"),
            variable=self.filter_saved_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.filter_online_var = tk.BooleanVar(value=self.db.settings.filter_online_only)
        ttk.Checkbutton(
            filter_primary,
            text=self._t("devices.filter_online"),
            variable=self.filter_online_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.filter_changed_var = tk.BooleanVar(
            value=self.db.settings.filter_changed_only
        )
        ttk.Checkbutton(
            filter_primary,
            text=self._t("devices.filter_alerts"),
            variable=self.filter_changed_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.devices_filtered_var = tk.StringVar(value="")
        ttk.Label(
            filter_primary,
            textvariable=self.devices_filtered_var,
            style="Muted.TLabel",
        ).pack(side=tk.LEFT, padx=(2, 0))

        filter_secondary = ttk.Frame(filter_bar)
        filter_secondary.grid(row=0, column=1, sticky="e")
        self._filter_secondary = filter_secondary

        self.columns_menubutton = ttk.Menubutton(
            filter_secondary,
            text=self._t("devices.columns"),
        )
        self.columns_menu = tk.Menu(self.columns_menubutton, tearoff=0)
        self.columns_menubutton.configure(menu=self.columns_menu)
        self.columns_menubutton.pack(side=tk.LEFT, padx=(0, 8))

        self.copy_row_btn = ttk.Button(
            filter_secondary,
            text=self._t("devices.copy_row"),
            style="Secondary.TButton",
            command=self._copy_selected_device_row,
        )
        self.copy_row_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.toggle_inspector_btn = ttk.Button(
            filter_secondary,
            text=self._t(
                "devices.details_hide" if self._inspector_visible else "devices.details_show"
            ),
            style="Secondary.TButton",
            command=self._toggle_inspector,
        )
        self.toggle_inspector_btn.pack(side=tk.LEFT)
        self._attach_tooltip(self.toggle_inspector_btn, lambda: self._t("tip.toggle_details"))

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
        self.columns_menu.add_command(
            label=self._t("devices.reset_column_order"),
            command=self._reset_column_order,
        )

        # Row 3: Responsive Workspace (Side-by-side on wide windows, stacked vertically on narrow windows)
        workspace = ttk.Frame(view)
        workspace.grid(row=3, column=0, sticky="nsew")
        self.devices_workspace = workspace

        # Primary Pane: Device Table
        table_container = ttk.Frame(workspace)
        self._table_container = table_container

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
        self._column_order: list[str] = self._normalize_column_order(
            self.db.settings.column_order, DEVICE_TABLE_COLUMNS
        )
        self._suppress_next_sort = False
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

        # Guided Empty State overlay (shown only when 0 rows are visible)
        self._devices_empty_frame = tk.Frame(
            table_container,
            bg=self._palette["surface"],
            highlightthickness=1,
            highlightbackground=self._palette["border"],
            padx=24,
            pady=18,
        )
        self._devices_empty_title_var = tk.StringVar(value="")
        self._devices_empty_desc_var = tk.StringVar(value="")
        self._devices_empty_title_lbl = tk.Label(
            self._devices_empty_frame,
            textvariable=self._devices_empty_title_var,
            font=self.font_card_title,
            bg=self._palette["surface"],
            fg=self._palette["fg"],
        )
        self._devices_empty_title_lbl.pack(pady=(0, 4))
        self._devices_empty_desc_lbl = tk.Label(
            self._devices_empty_frame,
            textvariable=self._devices_empty_desc_var,
            font=self.font_small,
            bg=self._palette["surface"],
            fg=self._palette["fg_muted"],
            wraplength=360,
            justify=tk.CENTER,
        )
        self._devices_empty_desc_lbl.pack(pady=(0, 10))
        self._devices_empty_action_btn = ttk.Button(
            self._devices_empty_frame,
            text=self._t("devices.scan_network"),
            style="Primary.TButton",
            command=self.start_network_scan,
        )
        self._devices_empty_action_btn.pack()

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<Button-3>", self._on_tree_right_click)
        self.tree.bind("<Control-c>", lambda _e: self._copy_selected_device_row())
        self.tree.bind("<Control-C>", lambda _e: self._copy_selected_device_row())
        self._attach_column_drag_reorder(
            self.tree,
            move_callback=self._move_device_column,
            suppress_attr="_suppress_next_sort",
        )

        # Secondary Pane: Collapsible & Vertically Scrollable Device Inspector
        self.inspector_pane = ttk.Frame(workspace, padding=(12, 0, 0, 0))
        self.inspector_pane.rowconfigure(0, weight=1)
        self.inspector_pane.columnconfigure(0, weight=1)

        self.inspector_canvas = tk.Canvas(
            self.inspector_pane,
            borderwidth=0,
            highlightthickness=0,
            bg=self._inspector_canvas_bg(),
        )
        self.inspector_scrollbar = ttk.Scrollbar(
            self.inspector_pane,
            orient=tk.VERTICAL,
            command=self.inspector_canvas.yview,
        )
        self.inspector_canvas.configure(yscrollcommand=self.inspector_scrollbar.set)
        self.inspector_canvas.grid(row=0, column=0, sticky="nsew")

        inspector_frame = ttk.Frame(self.inspector_canvas)
        self._inspector_inner_frame = inspector_frame
        self._inspector_window_id = self.inspector_canvas.create_window(
            (0, 0), window=inspector_frame, anchor="nw"
        )

        def _sync_inspector_scroll(_event: object = None) -> None:
            if not hasattr(self, "inspector_canvas") or not self.inspector_canvas.winfo_exists():
                return
            canvas_w = self.inspector_canvas.winfo_width()
            if canvas_w > 1:
                self.inspector_canvas.itemconfigure(self._inspector_window_id, width=canvas_w)
            bbox = self.inspector_canvas.bbox("all")
            if bbox:
                self.inspector_canvas.configure(scrollregion=bbox)
                content_h = bbox[3] - bbox[1]
                canvas_h = self.inspector_canvas.winfo_height()
                if canvas_h > 1 and content_h > canvas_h + 2:
                    self.inspector_scrollbar.grid(row=0, column=1, sticky="ns")
                else:
                    self.inspector_scrollbar.grid_remove()
                    self.inspector_canvas.yview_moveto(0.0)

        inspector_frame.bind("<Configure>", _sync_inspector_scroll)
        self.inspector_canvas.bind("<Configure>", _sync_inspector_scroll)

        def _on_inspector_mousewheel(event: tk.Event) -> None:
            if not self.inspector_scrollbar.winfo_ismapped():
                return
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
            if delta:
                self.inspector_canvas.yview_scroll(delta, "units")

        self.inspector_pane.bind(
            "<Enter>",
            lambda _e: self.inspector_canvas.bind_all("<MouseWheel>", _on_inspector_mousewheel),
        )
        self.inspector_pane.bind(
            "<Leave>",
            lambda _e: self.inspector_canvas.unbind_all("<MouseWheel>"),
        )

        self._layout_devices_workspace()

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
        self.copy_mac_btn = ttk.Button(
            editor_card,
            text=self._t("inspector.copy"),
            width=8,
            command=lambda: self._copy_to_clipboard(
                self.edit_mac_var.get(), self.copy_mac_btn, self._t("inspector.copy")
            ),
        )
        self.copy_mac_btn.grid(row=2, column=2, padx=(8, 0), pady=(0, 4))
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
        self.copy_ip_btn = ttk.Button(
            editor_card,
            text=self._t("inspector.copy"),
            width=8,
            command=lambda: self._copy_to_clipboard(
                self.edit_ip_var.get(), self.copy_ip_btn, self._t("inspector.copy")
            ),
        )
        self.copy_ip_btn.grid(row=5, column=2, padx=(8, 0), pady=(0, 4))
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

        # DHCP Server + Ping Latency / Quick Ping
        ttk.Label(editor_card, text=self._t("inspector.dhcp"), style="Card.TLabel").grid(
            row=8, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_dhcp_var = tk.StringVar(value=self._t("inspector.dhcp_no"))
        self.edit_dhcp_label = ttk.Label(
            editor_card, textvariable=self.edit_dhcp_var, style="Card.TLabel"
        )
        self.edit_dhcp_label.grid(row=8, column=1, columnspan=2, sticky=tk.W, pady=(0, 4))

        # Ping latency + Quick Ping button (aligned with Copy buttons in col 2)
        ttk.Label(editor_card, text=self._t("inspector.ping"), style="Card.TLabel").grid(
            row=9, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_latency_var = tk.StringVar(value="—")
        self.edit_latency_label = ttk.Label(
            editor_card, textvariable=self.edit_latency_var, style="CardMuted.TLabel"
        )
        self.edit_latency_label.grid(row=9, column=1, sticky=tk.W, pady=(0, 4))
        self.quick_ping_btn = ttk.Button(
            editor_card,
            text=self._t("inspector.ping_btn"),
            width=8,
            command=self._quick_ping_selected_device,
        )
        self.quick_ping_btn.grid(row=9, column=2, padx=(8, 0), pady=(0, 4))

        # Location (fixed placement, e.g. Living Room, Server Rack)
        ttk.Label(editor_card, text=self._t("inspector.location"), style="Card.TLabel").grid(
            row=10, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_location_var = tk.StringVar()
        self.location_entry = ttk.Entry(editor_card, textvariable=self.edit_location_var)
        self.location_entry.grid(
            row=10, column=1, columnspan=2, sticky="ew", pady=(0, 4)
        )

        # Notes
        ttk.Label(editor_card, text=self._t("inspector.notes"), style="Card.TLabel").grid(
            row=11, column=0, sticky=tk.W, pady=(0, 4), padx=(0, 8)
        )
        self.edit_notes_var = tk.StringVar()
        ttk.Entry(editor_card, textvariable=self.edit_notes_var).grid(
            row=11, column=1, columnspan=2, sticky="ew", pady=(0, 4)
        )

        # Cross-environment sightings (first / last seen per environment)
        ttk.Label(editor_card, text=self._t("inspector.seen_in"), style="Card.TLabel").grid(
            row=12, column=0, sticky=tk.NW, pady=(0, 4), padx=(0, 8)
        )
        self.edit_seen_in_var = tk.StringVar(value="—")
        ttk.Label(
            editor_card,
            textvariable=self.edit_seen_in_var,
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        ).grid(row=12, column=1, columnspan=2, sticky=tk.W, pady=(0, 4))

        # Detected Info (SSDP / UPnP / HTTP <title>)
        ttk.Label(editor_card, text=self._t("inspector.info"), style="Card.TLabel").grid(
            row=13, column=0, sticky=tk.NW, pady=(0, 6), padx=(0, 8)
        )
        self.edit_device_info_var = tk.StringVar(value="—")
        ttk.Label(
            editor_card,
            textvariable=self.edit_device_info_var,
            style="CardMuted.TLabel",
            wraplength=220,
            justify=tk.LEFT,
        ).grid(row=13, column=1, columnspan=2, sticky=tk.W, pady=(0, 6))

        flags_row = ttk.Frame(editor_card, style="CardBody.TFrame")
        flags_row.grid(row=14, column=0, columnspan=3, sticky="ew", pady=(0, 6))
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
        btn_row1.grid(row=15, column=0, columnspan=3, sticky="ew", pady=(0, 4))
        btn_row1.columnconfigure(0, weight=1)
        btn_row1.columnconfigure(1, weight=1)

        self.save_device_btn = ttk.Button(
            btn_row1,
            text=self._t("inspector.save"),
            style="Secondary.TButton",
            command=self._save_device_from_form,
        )
        self.save_device_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        # Track unsaved edits in the inspector form to highlight Save •
        self._inspector_dirty = False
        self._inspector_baseline = self._capture_inspector_snapshot()
        for var in (
            self.edit_name_var,
            self.edit_mac_var,
            self.edit_ip_var,
            self.edit_location_var,
            self.edit_notes_var,
            self.edit_saved_var,
            self.edit_mobile_var,
        ):
            var.trace_add("write", lambda *_: self._check_inspector_dirty())

        self.rescan_btn = ttk.Button(
            btn_row1,
            text=self._t("inspector.rescan"),
            width=13,
            style="Secondary.TButton",
            command=self._rescan_selected_device,
        )
        self.rescan_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        btn_row2 = ttk.Frame(editor_card, style="CardBody.TFrame")
        btn_row2.grid(row=16, column=0, columnspan=3, sticky="ew", pady=(0, 2))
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

    def _inspector_canvas_bg(self) -> str:
        if not self._is_dark_mode:
            style = ttk.Style(self.root)
            return style.lookup("TFrame", "background") or self._palette["bg"]
        return self._palette["bg"]

    def _layout_devices_workspace(self) -> None:
        """Position table and inspector side-by-side on wide windows or stacked on narrow windows."""
        if not hasattr(self, "devices_workspace") or not hasattr(self, "inspector_pane"):
            return
        ws = self.devices_workspace
        scale = self._dpi_scale()

        if not self._inspector_visible:
            self.inspector_pane.grid_remove()
            ws.rowconfigure(0, weight=1, minsize=0)
            ws.rowconfigure(1, weight=0, minsize=0)
            ws.columnconfigure(0, weight=1, minsize=0)
            ws.columnconfigure(1, weight=0, minsize=0)
            self._table_container.grid(row=0, column=0, columnspan=2, sticky="nsew")
            return

        if self._compact_layout:
            # Narrow window (< 980 logical px): stack inspector below table at full width
            self.inspector_pane.configure(padding=(0, 10, 0, 0))
            ws.columnconfigure(0, weight=1, minsize=0)
            ws.columnconfigure(1, weight=0, minsize=0)
            ws.rowconfigure(0, weight=3, minsize=int(round(160 * scale)))
            ws.rowconfigure(1, weight=2, minsize=int(round(190 * scale)))
            self._table_container.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self.inspector_pane.grid(row=1, column=0, columnspan=2, sticky="nsew")
        else:
            # Wide window: side-by-side with guaranteed minimum inspector width so controls never clip
            self.inspector_pane.configure(padding=(12, 0, 0, 0))
            ws.rowconfigure(0, weight=1, minsize=0)
            ws.rowconfigure(1, weight=0, minsize=0)
            ws.columnconfigure(0, weight=1, minsize=int(round(420 * scale)))
            ws.columnconfigure(1, weight=0, minsize=int(round(345 * scale)))
            self._table_container.grid(row=0, column=0, columnspan=1, sticky="nsew")
            self.inspector_pane.grid(row=0, column=1, columnspan=1, sticky="nsew")

    def _set_inspector_visible(self, visible: bool, persist: bool = False) -> None:
        self._inspector_visible = bool(visible)
        self._layout_devices_workspace()
        if hasattr(self, "toggle_inspector_btn"):
            self.toggle_inspector_btn.configure(
                text=self._t(
                    "devices.details_hide" if self._inspector_visible else "devices.details_show"
                )
            )
        if persist:
            self.db.settings.inspector_visible = self._inspector_visible
            self.db.save()

    def _toggle_inspector(self) -> None:
        self._set_inspector_visible(not self._inspector_visible, persist=True)

    def _apply_devices_responsive_layout(self, compact: bool, ultra_compact: bool = False) -> None:
        """Reflow Devices header, KPI strip, filter bar, and workspace for narrow window widths."""
        if not hasattr(self, "_devices_actions"):
            return

        # Keep header & filter bars on a single row at 820px+ to preserve vertical space;
        # only wrap onto a second row on ultra-narrow viewports.
        if ultra_compact:
            self._devices_title_wrap.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            self._devices_actions.grid_configure(
                row=1, column=0, columnspan=2, sticky="w", pady=(6, 0)
            )
            self._filter_primary.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            self._filter_secondary.grid_configure(
                row=1, column=0, columnspan=2, sticky="w", pady=(6, 0)
            )
        else:
            self._devices_title_wrap.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            self._devices_actions.grid_configure(
                row=0, column=1, columnspan=1, sticky="e", pady=(0, 0)
            )
            self._filter_primary.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            self._filter_secondary.grid_configure(
                row=0, column=1, columnspan=1, sticky="e", pady=(0, 0)
            )

        self.subnet_entry.configure(width=16 if compact else 19)
        self.scan_btn.configure(width=14 if compact else 16)
        self.search_entry.configure(width=13 if compact else 22)

        # Tighten vertical chrome spacing on compact windows to give table & inspector more height
        self._devices_header.grid_configure(pady=(0, 6 if compact else 8))
        self._overview_bar.grid_configure(pady=(0, 6 if compact else 12))
        self._filter_bar.grid_configure(pady=(0, 6 if compact else 10))
        if hasattr(self, "content_host"):
            self.content_host.configure(padding=10 if compact else 16)

        if hasattr(self, "_clear_alerts_btn"):
            if ultra_compact:
                self._kpi_strip.grid_configure(row=0, column=0, columnspan=2, sticky="w")
                self._clear_alerts_btn.grid_configure(
                    row=1, column=0, columnspan=2, sticky="w", pady=(6, 0)
                )
            else:
                self._kpi_strip.grid_configure(row=0, column=0, columnspan=1, sticky="w")
                self._clear_alerts_btn.grid_configure(
                    row=0, column=1, columnspan=1, sticky="e", pady=(0, 0)
                )

        tile_padx = 8 if compact else 12
        tile_pady = 4 if compact else 6
        outer_gap = 5 if compact else 8
        for tile in self._kpi_tiles.values():
            outer = tile.get("outer")
            inner = tile.get("inner")
            if isinstance(outer, tk.Frame) and outer.winfo_exists():
                outer.pack_configure(padx=(0, outer_gap))
            if isinstance(inner, tk.Frame) and inner.winfo_exists():
                inner.configure(padx=tile_padx, pady=tile_pady)
        self._layout_devices_workspace()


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


    def _apply_visible_columns(self) -> None:
        order = self._normalize_column_order(
            getattr(self, "_column_order", []), DEVICE_TABLE_COLUMNS
        )
        self._column_order = order
        visible = [col for col in order if self._column_vars[col].get()]
        if not visible:
            first_col = order[0]
            self._column_vars[first_col].set(True)
            visible = [first_col]
        self.tree.configure(displaycolumns=visible)


    def _move_device_column(self, src_col: str, dst_col: str) -> None:
        if src_col == dst_col or src_col not in self._column_order or dst_col not in self._column_order:
            return
        self._column_order.remove(src_col)
        dst_idx = self._column_order.index(dst_col)
        self._column_order.insert(dst_idx, src_col)
        self._apply_visible_columns()
        self.db.settings.column_order = list(self._column_order)
        self.db.save()


    def _reset_column_order(self) -> None:
        self._column_order = [col for col, _, _ in DEVICE_TABLE_COLUMNS]
        self._apply_visible_columns()
        self.db.settings.column_order = []
        self.db.save()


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
        if getattr(self, "_suppress_next_sort", False):
            self._suppress_next_sort = False
            return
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
        if col == "ping":
            return (
                (0, dev.latency_ms)
                if (dev.online and dev.latency_ms is not None)
                else (1, float("inf"))
            )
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
                    f"{dev.name} {dev.hostname} {dev.device_info} {dev.location} {mobile_token} "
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
                self._format_latency_ms(dev.latency_ms if dev.online else None),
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

        self._update_devices_filter_controls(len(all_devices), len(filtered))
        self._update_devices_empty_state(len(all_devices), len(filtered))

    def _update_devices_filter_controls(self, total: int, shown: int) -> None:
        if hasattr(self, "clear_search_btn"):
            if self.search_var.get():
                if not self.clear_search_btn.winfo_manager():
                    self.clear_search_btn.pack(side=tk.LEFT, padx=(2, 0))
            else:
                self.clear_search_btn.pack_forget()
        if hasattr(self, "devices_filtered_var"):
            has_filter = bool(
                self.search_var.get().strip()
                or self.filter_saved_var.get()
                or self.filter_online_var.get()
                or self.filter_changed_var.get()
            )
            if has_filter and total > 0:
                self.devices_filtered_var.set(
                    self._t("devices.showing_filtered", shown=shown, total=total)
                )
            else:
                self.devices_filtered_var.set("")

    def _clear_all_device_filters(self) -> None:
        self.search_var.set("")
        self.filter_saved_var.set(False)
        self.filter_online_var.set(False)
        self.filter_changed_var.set(False)
        self._on_filter_changed()

    def _update_devices_empty_state(self, total: int, shown: int) -> None:
        if not hasattr(self, "_devices_empty_frame"):
            return
        if shown > 0:
            self._devices_empty_frame.place_forget()
            return
        if total == 0:
            self._devices_empty_title_var.set(
                self._t("empty.devices_title", env=self._active_environment)
            )
            self._devices_empty_desc_var.set(self._t("empty.devices_desc"))
            self._devices_empty_action_btn.configure(
                text=self._t("devices.scan_network"),
                style="Primary.TButton",
                command=self.start_network_scan,
            )
        else:
            self._devices_empty_title_var.set(self._t("empty.filtered_title"))
            self._devices_empty_desc_var.set(self._t("empty.filtered_desc", total=total))
            self._devices_empty_action_btn.configure(
                text=self._t("empty.clear_filters"),
                style="Secondary.TButton",
                command=self._clear_all_device_filters,
            )
        self._devices_empty_frame.place(relx=0.5, rely=0.52, anchor="center")

    def _refresh_devices_empty_theme(self) -> None:
        if not hasattr(self, "_devices_empty_frame") or not self._devices_empty_frame.winfo_exists():
            return
        pal = self._palette
        self._devices_empty_frame.configure(
            bg=pal["surface"],
            highlightbackground=pal["border"],
            highlightcolor=pal["border"],
        )
        self._devices_empty_title_lbl.configure(bg=pal["surface"], fg=pal["fg"])
        self._devices_empty_desc_lbl.configure(bg=pal["surface"], fg=pal["fg_muted"])

    def _capture_inspector_snapshot(self) -> tuple[object, ...]:
        return (
            self.edit_name_var.get().strip(),
            self.edit_mac_var.get().strip(),
            self.edit_ip_var.get().strip(),
            self.edit_location_var.get().strip(),
            self.edit_notes_var.get().strip(),
            bool(self.edit_saved_var.get()),
            bool(self.edit_mobile_var.get()),
        )

    def _mark_inspector_clean(self) -> None:
        self._inspector_baseline = self._capture_inspector_snapshot()
        self._inspector_dirty = False
        if hasattr(self, "save_device_btn"):
            self.save_device_btn.configure(
                text=self._t("inspector.save"), style="Secondary.TButton"
            )

    def _check_inspector_dirty(self) -> None:
        if not hasattr(self, "save_device_btn"):
            return
        dirty = self._capture_inspector_snapshot() != getattr(self, "_inspector_baseline", ())
        if dirty == self._inspector_dirty:
            return
        self._inspector_dirty = dirty
        self.save_device_btn.configure(
            text=self._t("inspector.save_dirty" if dirty else "inspector.save"),
            style="Primary.TButton" if dirty else "Secondary.TButton",
        )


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


    def _copy_selected_device_row(self) -> None:
        sel = self.tree.selection()
        self._copy_tree_rows(
            self.tree,
            DEVICE_TABLE_COLUMNS,
            sel,
            include_header=False,
            label_name="device row",
        )
        if sel and hasattr(self, "copy_row_btn"):
            self._flash_copy_button(self.copy_row_btn, self._t("devices.copy_row"))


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
        self._update_latency_display(dev.latency_ms if dev.online else None)
        self.edit_seen_in_var.set(self._format_environment_sightings(dev))
        self.edit_device_info_var.set(dev.device_info or "—")
        self.edit_saved_var.set(True if dev.saved else True)
        self.edit_mobile_var.set(bool(dev.is_mobile))
        self._sync_location_entry_state()
        self._mark_inspector_clean()

    @staticmethod
    def _format_latency_ms(latency_ms: float | None) -> str:
        if latency_ms is None:
            return "—"
        if latency_ms < 1.0:
            return "<1 ms"
        if latency_ms.is_integer():
            return f"{int(latency_ms)} ms"
        return f"{latency_ms:.1f} ms"

    def _update_latency_display(self, latency_ms: float | None) -> None:
        if not hasattr(self, "edit_latency_var"):
            return
        self.edit_latency_var.set(self._format_latency_ms(latency_ms))
        if latency_ms is None:
            self.edit_latency_label.configure(style="CardMuted.TLabel")
        elif latency_ms < 50.0:
            self.edit_latency_label.configure(style="CardSuccess.TLabel")
        else:
            self.edit_latency_label.configure(style="CardWarning.TLabel")

    def _quick_ping_selected_device(self) -> None:
        ip = self.edit_ip_var.get().strip()
        if not ip:
            return
        mac = self._selected_mac
        if hasattr(self, "quick_ping_btn"):
            self.quick_ping_btn.configure(
                state=tk.DISABLED, text=self._t("inspector.ping_running")
            )

        def worker() -> None:
            alive, latency_ms = ping_host_with_latency(ip, timeout_ms=1000)
            self._run_on_ui(self._on_quick_ping_done, mac, ip, alive, latency_ms)

        threading.Thread(target=worker, daemon=True).start()

    def _on_quick_ping_done(
        self,
        mac: str | None,
        ip: str,
        alive: bool,
        latency_ms: float | None,
    ) -> None:
        if hasattr(self, "quick_ping_btn") and self.quick_ping_btn.winfo_exists():
            self.quick_ping_btn.configure(
                state=tk.NORMAL, text=self._t("inspector.ping_btn")
            )
        if mac and mac in self.db.devices:
            dev = self.db.devices[mac]
            dev.latency_ms = latency_ms if alive else None
            self._refresh_device_table()
        if self.edit_ip_var.get().strip() == ip:
            self._update_latency_display(latency_ms if alive else None)
        if alive:
            self.status_var.set(
                self._t("status.ping_ok", ip=ip, latency=self._format_latency_ms(latency_ms))
            )
        else:
            self.status_var.set(self._t("status.ping_fail", ip=ip))

    def _open_continuous_ping_terminal(self, ip: str) -> None:
        if not ip:
            return
        try:
            subprocess.Popen(["cmd.exe", "/c", "start", f"Ping {ip}", "ping", "-t", ip])
            self.status_var.set(self._t("status.ping_terminal", ip=ip))
        except Exception as exc:
            self.status_var.set(f"Ping failed for {ip}: {exc}")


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
                label=self._t("ctx.wol", mac=dev.mac),
                command=lambda d=dev: self._send_wol_to_device(d),
            )
            if urls or dev.ip:
                menu.add_separator()
        if urls:
            for port, url in urls:
                if port in RDP_PORTS or url.startswith("rdp://"):
                    item_label = self._t("ctx.rdp", ip=dev.ip, port=port)
                elif port in SSH_PORTS or url.startswith("ssh://"):
                    item_label = self._t("ctx.ssh", ip=dev.ip, port=port)
                else:
                    icon = "🔒" if url.startswith("https://") else "🌐"
                    item_label = self._t("ctx.open_url", icon=icon, url=url, port=port)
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
                    label=self._t("ctx.open_all_web", count=len(web_only)),
                    command=lambda u_list=web_only: [
                        webbrowser.open(u) for _, u in u_list
                    ],
                )
        elif dev.ip:
            menu.add_command(
                label=self._t("ctx.open_http", ip=dev.ip),
                command=lambda ip=dev.ip: webbrowser.open(f"http://{ip}"),
            )
            menu.add_command(
                label=self._t("ctx.open_https", ip=dev.ip),
                command=lambda ip=dev.ip: webbrowser.open(f"https://{ip}"),
            )

        menu.add_separator()
        if dev.ip:
            menu.add_command(
                label=self._t("ctx.ping_t", ip=dev.ip),
                command=lambda ip=dev.ip: self._open_continuous_ping_terminal(ip),
            )
            menu.add_separator()
        clicked_cell = self._get_clicked_cell(
            self.tree, event, dev.mac, DEVICE_TABLE_COLUMNS
        )
        if clicked_cell is not None:
            col_label, cell_val = clicked_cell
            preview = cell_val if len(cell_val) <= 36 else f"{cell_val[:33]}..."
            menu.add_command(
                label=self._t("ctx.copy_cell", col=col_label, preview=preview),
                command=lambda v=cell_val: self._copy_to_clipboard(v),
            )
        menu.add_command(
            label=self._t("ctx.copy_row"),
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
                label=self._t("ctx.copy_ip", ip=dev.ip),
                command=lambda ip=dev.ip: self._copy_to_clipboard(ip),
            )
        menu.add_command(
            label=self._t("ctx.copy_mac", mac=dev.mac),
            command=lambda m=dev.mac: self._copy_to_clipboard(m),
        )
        menu.add_command(
            label=self._t("ctx.copy_all"),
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


    def _prepare_new_device_form(self) -> None:
        self._switch_view("devices")
        if not self._inspector_visible:
            self._set_inspector_visible(True, persist=False)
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
        self._update_latency_display(None)
        self.edit_location_var.set("")
        self.edit_notes_var.set("")
        self.edit_seen_in_var.set("—")
        self.edit_device_info_var.set("—")
        self.edit_saved_var.set(True)
        self.edit_mobile_var.set(False)
        self._sync_location_entry_state()
        self._render_web_buttons(None)
        self._mark_inspector_clean()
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


"""Windows 11 Desktop GUI for Network Device Monitor."""

from __future__ import annotations

import ctypes
import ipaddress
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import webbrowser

from .database import DeviceDatabase
from .models import (
    RDP_PORTS,
    SSH_PORTS,
    ChangeEvent,
    Device,
    is_valid_mac,
    normalize_mac,
    port_to_url,
)
from .notifier import send_windows_toast
from .scanner import (
    _ping_host,
    detect_dhcp_servers,
    detect_local_ip_and_subnet,
    scan_device_ports,
    scan_network,
    send_wol_magic_packet,
)

INTERVAL_OPTIONS: dict[str, int] = {
    "1 min": 60,
    "2 min": 120,
    "5 min": 300,
    "10 min": 600,
    "15 min": 900,
    "30 min": 1800,
}


def enable_high_dpi() -> None:
    """Enable Windows 11 Per-Monitor High-DPI scaling."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class DeviceMonitorApp:
    """Main Tkinter/ttk application window for monitoring network devices on Windows 11."""

    def __init__(self, root: tk.Tk, db: DeviceDatabase | None = None) -> None:
        self.root = root
        self.db = db or DeviceDatabase()
        self.root.title("Network Device Monitor — Windows 11")
        self.root.minsize(1050, 660)
        self._restore_window_geometry()

        self._is_scanning = False
        self._cancel_scan = False
        self._auto_scan_after_id: str | None = None
        self._selected_mac: str | None = self.db.settings.selected_mac or None
        self._sort_col: str = self.db.settings.sort_col or "ip"
        self._sort_desc: bool = self.db.settings.sort_desc

        local_ip, auto_subnet = detect_local_ip_and_subnet()
        self.local_ip = local_ip
        self.default_subnet = self.db.settings.subnet or auto_subnet

        self._configure_styles()
        self._build_ui()
        self._refresh_device_table()
        self._refresh_history_table()
        if self._selected_mac and self._selected_mac in self.db.devices:
            dev = self.db.devices[self._selected_mac]
            self._populate_form(dev)
            self._render_web_buttons(dev)
        self._schedule_auto_scan_if_enabled()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _restore_window_geometry(self) -> None:
        geom = self.db.settings.window_geometry or "1340x820"
        try:
            self.root.geometry(geom)
        except Exception:
            self.root.geometry("1340x820")
        if self.db.settings.window_maximized:
            try:
                self.root.state("zoomed")
            except Exception:
                pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")

        default_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")
        header_font = ("Segoe UI", 10, "bold")

        self.root.option_add("*Font", default_font)
        style.configure("Treeview", font=default_font, rowheight=28)
        style.configure("Treeview.Heading", font=header_font)
        style.configure("Accent.TButton", font=bold_font, padding=(10, 4))
        style.configure("Action.TButton", padding=(8, 4))
        style.configure("Web.TButton", font=("Segoe UI", 9, "bold"), padding=(8, 4))
        style.configure("Card.TLabelframe", padding=10)
        style.configure("Card.TLabelframe.Label", font=bold_font)

    def _build_ui(self) -> None:
        # 1. Top Control Toolbar
        top_frame = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        top_frame.pack(fill=tk.X)

        ttk.Label(top_frame, text="Subnet:").pack(side=tk.LEFT, padx=(0, 4))
        self.subnet_var = tk.StringVar(value=self.default_subnet)
        subnet_entry = ttk.Entry(top_frame, textvariable=self.subnet_var, width=18)
        subnet_entry.pack(side=tk.LEFT, padx=(0, 8))

        self.scan_btn = ttk.Button(
            top_frame,
            text="🔍 Scan Network Now",
            style="Accent.TButton",
            command=self.start_network_scan,
        )
        self.scan_btn.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            top_frame,
            text="⚙ Ports...",
            style="Action.TButton",
            command=self._open_ports_dialog,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            top_frame,
            text="＋ New Device",
            style="Action.TButton",
            command=self._prepare_new_device_form,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            top_frame,
            text="📤 Export...",
            style="Action.TButton",
            command=self._export_devices_dialog,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            top_frame,
            text="📥 Import...",
            style="Action.TButton",
            command=self._import_devices_dialog,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Separator(top_frame, orient=tk.VERTICAL).pack(
            side=tk.LEFT, fill=tk.Y, padx=6, pady=2
        )

        # Auto-scan controls
        self.auto_scan_var = tk.BooleanVar(value=self.db.settings.auto_scan_enabled)
        ttk.Checkbutton(
            top_frame,
            text="Auto-Scan every",
            variable=self.auto_scan_var,
            command=self._on_settings_changed,
        ).pack(side=tk.LEFT, padx=(4, 4))

        self.interval_var = tk.StringVar(
            value=self._sec_to_interval_label(self.db.settings.scan_interval_sec)
        )
        interval_cb = ttk.Combobox(
            top_frame,
            textvariable=self.interval_var,
            values=list(INTERVAL_OPTIONS.keys()),
            width=8,
            state="readonly",
        )
        interval_cb.pack(side=tk.LEFT, padx=(0, 12))
        interval_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_settings_changed())

        # Toast notifications toggle
        self.toast_var = tk.BooleanVar(value=self.db.settings.toast_notifications)
        ttk.Checkbutton(
            top_frame,
            text="Win11 Toast Alerts",
            variable=self.toast_var,
            command=self._on_settings_changed,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            top_frame,
            text="🔔 Test Alert",
            command=self._test_toast,
        ).pack(side=tk.LEFT, padx=(0, 6))

        # Progress bar & status on the right of top bar
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            top_frame,
            variable=self.progress_var,
            maximum=1.0,
            length=150,
            mode="determinate",
        )
        self.progress_bar.pack(side=tk.RIGHT, padx=(8, 0))

        self.status_var = tk.StringVar(
            value=f"Ready (Local IP: {self.local_ip})"
        )
        ttk.Label(top_frame, textvariable=self.status_var, foreground="#444444").pack(
            side=tk.RIGHT, padx=(8, 4)
        )

        # 2. Filter & Summary Bar
        filter_frame = ttk.Frame(self.root, padding=(12, 4, 12, 6))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filter:").pack(side=tk.LEFT, padx=(0, 4))
        self.search_var = tk.StringVar(value=self.db.settings.search_query)
        self.search_var.trace_add("write", lambda *_: self._on_filter_changed())
        search_entry = ttk.Entry(filter_frame, textvariable=self.search_var, width=26)
        search_entry.pack(side=tk.LEFT, padx=(0, 10))

        self.filter_saved_var = tk.BooleanVar(value=self.db.settings.filter_saved_only)
        ttk.Checkbutton(
            filter_frame,
            text="Saved in DB Only",
            variable=self.filter_saved_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.filter_online_var = tk.BooleanVar(value=self.db.settings.filter_online_only)
        ttk.Checkbutton(
            filter_frame,
            text="Online Only",
            variable=self.filter_online_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.filter_changed_var = tk.BooleanVar(
            value=self.db.settings.filter_changed_only
        )
        ttk.Checkbutton(
            filter_frame,
            text="⚠ Unacknowledged Changes Only",
            variable=self.filter_changed_var,
            command=self._on_filter_changed,
        ).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(
            filter_frame,
            text="✓ Acknowledge All Alerts",
            command=self._acknowledge_all,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.summary_var = tk.StringVar(value="")
        ttk.Label(
            filter_frame,
            textvariable=self.summary_var,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.RIGHT)

        # 3. Vertical PanedWindow: Upper (Device Table + Details), Lower (Change History)
        outer_paned = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        outer_paned.pack(fill=tk.BOTH, expand=True, padx=12, pady=(2, 12))

        upper_paned = ttk.PanedWindow(outer_paned, orient=tk.HORIZONTAL)
        outer_paned.add(upper_paned, weight=3)

        # 3a. Left Pane: Device Table
        table_container = ttk.Frame(upper_paned)
        upper_paned.add(table_container, weight=3)

        columns = (
            "status",
            "saved",
            "name",
            "mac",
            "vendor",
            "ip",
            "ports",
            "web",
            "change",
        )
        self.tree = ttk.Treeview(
            table_container,
            columns=columns,
            show="headings",
            selectmode="browse",
        )

        headings = {
            "status": ("Status", 145),
            "saved": ("DB", 75),
            "name": ("Device Name", 155),
            "mac": ("MAC Address", 130),
            "vendor": ("Manufacturer", 150),
            "ip": ("IP Address", 110),
            "ports": ("Open Ports", 125),
            "web": ("Web-Management (Double/Right-Click)", 260),
            "change": ("Latest Parameter Change / Seen", 210),
        }
        for col, (label, width) in headings.items():
            self.tree.heading(
                col,
                text=label,
                command=lambda c=col: self._sort_by_column(c),
            )
            self.tree.column(col, width=width, minwidth=65, anchor=tk.W)

        # Row color tags
        self.tree.tag_configure(
            "changed", background="#FFF3CD", foreground="#664D03"
        )
        self.tree.tag_configure(
            "online_saved", background="#E8F5E9", foreground="#1B5E20"
        )
        self.tree.tag_configure(
            "offline_saved", background="#FDECEA", foreground="#842029"
        )
        self.tree.tag_configure(
            "unsaved_online", background="#EEF4FF", foreground="#1E3A8A"
        )
        self.tree.tag_configure(
            "unsaved_offline", background="#F5F5F5", foreground="#777777"
        )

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

        # 3b. Right Pane: Selected Device Inspector & Quick Web Access
        inspector_frame = ttk.Frame(upper_paned, padding=(8, 0, 0, 0))
        upper_paned.add(inspector_frame, weight=1)

        # Device Database Editor Card
        editor_card = ttk.LabelFrame(
            inspector_frame,
            text="Device Database Entry",
            style="Card.TLabelframe",
        )
        editor_card.pack(fill=tk.X, pady=(0, 8))

        editor_card.columnconfigure(1, weight=1)

        ttk.Label(editor_card, text="Device Name:").grid(
            row=0, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_name_var = tk.StringVar()
        self.name_entry = ttk.Entry(editor_card, textvariable=self.edit_name_var)
        self.name_entry.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
        self.name_entry.bind("<Return>", lambda _e: self._save_device_from_form())

        ttk.Label(editor_card, text="MAC Address:").grid(
            row=1, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_mac_var = tk.StringVar()
        self.mac_entry = ttk.Entry(editor_card, textvariable=self.edit_mac_var)
        self.mac_entry.grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Button(
            editor_card,
            text="Copy",
            width=6,
            command=lambda: self._copy_to_clipboard(self.edit_mac_var.get()),
        ).grid(row=1, column=2, padx=(4, 0), pady=4)

        ttk.Label(editor_card, text="Manufacturer:").grid(
            row=2, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_vendor_var = tk.StringVar(value="—")
        ttk.Label(
            editor_card, textvariable=self.edit_vendor_var, foreground="#333333"
        ).grid(row=2, column=1, columnspan=2, sticky=tk.W, pady=4)

        ttk.Label(editor_card, text="IP Address:").grid(
            row=3, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_ip_var = tk.StringVar()
        self.ip_entry = ttk.Entry(editor_card, textvariable=self.edit_ip_var)
        self.ip_entry.grid(row=3, column=1, sticky="ew", pady=4)
        ttk.Button(
            editor_card,
            text="Copy",
            width=6,
            command=lambda: self._copy_to_clipboard(self.edit_ip_var.get()),
        ).grid(row=3, column=2, padx=(4, 0), pady=4)

        ttk.Label(editor_card, text="Hostname:").grid(
            row=4, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_hostname_var = tk.StringVar(value="-")
        ttk.Label(
            editor_card, textvariable=self.edit_hostname_var, foreground="#555555"
        ).grid(row=4, column=1, columnspan=2, sticky=tk.W, pady=4)

        ttk.Label(editor_card, text="DHCP Server:").grid(
            row=5, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_dhcp_var = tk.StringVar(value="No")
        self.edit_dhcp_label = ttk.Label(
            editor_card, textvariable=self.edit_dhcp_var, foreground="#555555"
        )
        self.edit_dhcp_label.grid(row=5, column=1, columnspan=2, sticky=tk.W, pady=4)

        ttk.Label(editor_card, text="Notes:").grid(
            row=6, column=0, sticky=tk.W, pady=4, padx=(0, 6)
        )
        self.edit_notes_var = tk.StringVar()
        ttk.Entry(editor_card, textvariable=self.edit_notes_var).grid(
            row=6, column=1, columnspan=2, sticky="ew", pady=4
        )

        self.edit_saved_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            editor_card,
            text="Saved in Device Database (monitored)",
            variable=self.edit_saved_var,
        ).grid(row=7, column=0, columnspan=3, sticky=tk.W, pady=(4, 8))

        btn_row1 = ttk.Frame(editor_card)
        btn_row1.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(2, 2))
        btn_row1.columnconfigure(0, weight=1)
        btn_row1.columnconfigure(1, weight=1)

        ttk.Button(
            btn_row1,
            text="💾 Save Device",
            style="Accent.TButton",
            command=self._save_device_from_form,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ttk.Button(
            btn_row1,
            text="🔄 Rescan Device",
            style="Action.TButton",
            command=self._rescan_selected_device,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        btn_row2 = ttk.Frame(editor_card)
        btn_row2.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        btn_row2.columnconfigure(0, weight=1)
        btn_row2.columnconfigure(1, weight=1)

        ttk.Button(
            btn_row2,
            text="✓ Clear Alert",
            command=self._acknowledge_selected,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ttk.Button(
            btn_row2,
            text="🗑 Delete Device",
            command=self._delete_selected_device,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.wol_btn = ttk.Button(
            editor_card,
            text="⚡ Send Wake-on-LAN (WoL) Magic Packet",
            style="Accent.TButton",
            state=tk.DISABLED,
            command=self._send_wol_selected_device,
        )
        self.wol_btn.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        # Web-Management Quick Access Card
        self.web_card = ttk.LabelFrame(
            inspector_frame,
            text="Web-Management & Open Ports",
            style="Card.TLabelframe",
        )
        self.web_card.pack(fill=tk.BOTH, expand=True)

        self.web_buttons_container = ttk.Frame(self.web_card)
        self.web_buttons_container.pack(fill=tk.BOTH, expand=True)
        self._render_web_buttons(None)

        # 4. Bottom Pane: Parameter Change History Log
        history_frame = ttk.LabelFrame(
            outer_paned,
            text="Parameter Change History & Alerts Log",
            style="Card.TLabelframe",
        )
        outer_paned.add(history_frame, weight=1)

        hist_top = ttk.Frame(history_frame)
        hist_top.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(
            hist_top,
            text="Tracks changes to IP address, open ports, online/offline state, and newly discovered devices.",
            foreground="#555555",
        ).pack(side=tk.LEFT)
        ttk.Button(
            hist_top,
            text="Clear History",
            command=self._clear_history,
        ).pack(side=tk.RIGHT)

        hist_table_frame = ttk.Frame(history_frame)
        hist_table_frame.pack(fill=tk.BOTH, expand=True)

        hist_cols = ("time", "type", "device", "mac", "old", "new", "desc")
        self.hist_tree = ttk.Treeview(
            hist_table_frame,
            columns=hist_cols,
            show="headings",
            height=6,
        )
        hist_headings = {
            "time": ("Timestamp", 140),
            "type": ("Change Type", 125),
            "device": ("Device Name", 150),
            "mac": ("MAC Address", 135),
            "old": ("Previous Value", 150),
            "new": ("New Value", 150),
            "desc": ("Details", 420),
        }
        for col, (label, width) in hist_headings.items():
            self.hist_tree.heading(col, text=label)
            self.hist_tree.column(col, width=width, minwidth=60, anchor=tk.W)

        self.hist_tree.tag_configure("IP_CHANGED", background="#FFF3CD")
        self.hist_tree.tag_configure("PORTS_CHANGED", background="#E0F2FE")
        self.hist_tree.tag_configure("STATUS_CHANGED", background="#FDECEA")
        self.hist_tree.tag_configure("NEW_DEVICE", background="#E8F5E9")
        self.hist_tree.tag_configure("DHCP_CHANGED", background="#EDE9FE")
        self.hist_tree.tag_configure("DHCP_CONFLICT", background="#F8D7DA")

        hist_scroll = ttk.Scrollbar(
            hist_table_frame, orient=tk.VERTICAL, command=self.hist_tree.yview
        )
        self.hist_tree.configure(yscrollcommand=hist_scroll.set)
        self.hist_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        hist_scroll.pack(side=tk.RIGHT, fill=tk.Y)

    # ------------------------------------------------------------------
    # Table Population & Sorting
    # ------------------------------------------------------------------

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
            dhcp_summary = f"👑 DHCP: {dhcp_devs[0].ip}"
        elif len(dhcp_devs) > 1:
            dhcp_summary = f"⚠ DHCP Servers: {len(dhcp_devs)}!"
        else:
            dhcp_summary = "DHCP: —"

        self.summary_var.set(
            f"Total: {total_count}  |  Saved: {saved_count}  |  "
            f"Online: {online_count}  |  Offline (Saved): {offline_saved_count}  |  "
            f"{dhcp_summary}  |  ⚠ Alerts: {alert_count}"
        )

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
                haystack = (
                    f"{dev.name} {dev.hostname} {dev.mac} {dev.manufacturer} {dev.ip} {ports_str} {dev.notes} {dhcp_token}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(dev)

        filtered.sort(key=self._device_sort_key, reverse=self._sort_desc)

        self.tree.delete(*self.tree.get_children())
        for dev in filtered:
            status_str = self._format_status(dev)
            saved_str = "★ Saved" if dev.saved else "Discovered"
            ports_str = (
                ", ".join(map(str, dev.open_ports)) if dev.open_ports else "—"
            )
            urls = [u for _, u in dev.web_urls()]
            web_str = ", ".join(urls) if urls else "—"
            change_str = dev.last_change_summary or (
                f"Seen: {dev.last_seen}" if dev.last_seen else "Never seen"
            )

            tag = self._row_tag(dev)
            self.tree.insert(
                "",
                tk.END,
                iid=dev.mac,
                values=(
                    status_str,
                    saved_str,
                    dev.display_name,
                    dev.mac,
                    dev.manufacturer,
                    dev.ip or "—",
                    ports_str,
                    web_str,
                    change_str,
                ),
                tags=(tag,),
            )

        if self._selected_mac and self.tree.exists(self._selected_mac):
            self.tree.selection_set(self._selected_mac)

    @staticmethod
    def _format_status(dev: Device) -> str:
        prefix = "⚠ " if dev.has_unacknowledged_change else ""
        state = "● Online" if dev.online else "○ Offline"
        dhcp_badge = " 👑 DHCP" if (dev.online and dev.is_dhcp_server) else ""
        return f"{prefix}{state}{dhcp_badge}"

    @staticmethod
    def _row_tag(dev: Device) -> str:
        if dev.has_unacknowledged_change:
            return "changed"
        if dev.saved:
            return "online_saved" if dev.online else "offline_saved"
        return "unsaved_online" if dev.online else "unsaved_offline"

    def _refresh_history_table(self) -> None:
        self.hist_tree.delete(*self.hist_tree.get_children())
        for evt in self.db.history[:200]:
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

    def _populate_form(self, dev: Device) -> None:
        self.edit_name_var.set(dev.name)
        self.edit_mac_var.set(dev.mac)
        self.edit_vendor_var.set(dev.manufacturer or "—")
        self.edit_ip_var.set(dev.ip)
        self.edit_hostname_var.set(dev.hostname or "—")
        if dev.online and dev.is_dhcp_server:
            self.edit_dhcp_var.set("👑 Active DHCP Server")
            self.edit_dhcp_label.configure(foreground="#1B5E20")
        elif dev.is_dhcp_server:
            self.edit_dhcp_var.set("Last known DHCP Server (Offline)")
            self.edit_dhcp_label.configure(foreground="#664D03")
        else:
            self.edit_dhcp_var.set("No")
            self.edit_dhcp_label.configure(foreground="#555555")
        self.edit_notes_var.set(dev.notes)
        self.edit_saved_var.set(True if dev.saved else True)
        if dev.saved and not dev.online:
            self.wol_btn.configure(state=tk.NORMAL)
        else:
            self.wol_btn.configure(state=tk.DISABLED)

    def _render_web_buttons(self, dev: Device | None) -> None:
        for child in self.web_buttons_container.winfo_children():
            child.destroy()

        if dev is None:
            ttk.Label(
                self.web_buttons_container,
                text="Select a device in the table to view its open ports and launch its web-management interface.",
                wraplength=280,
                foreground="#666666",
            ).pack(anchor=tk.W, pady=6)
            return

        header_text = f"{dev.display_name} ({dev.ip or 'No IP'})"
        ttk.Label(
            self.web_buttons_container,
            text=header_text,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        if dev.saved and not dev.online:
            wol_frame = ttk.Frame(self.web_buttons_container)
            wol_frame.pack(fill=tk.X, pady=(0, 8))
            ttk.Label(
                wol_frame,
                text="Saved device is currently Offline:",
                foreground="#842029",
            ).pack(anchor=tk.W, pady=(0, 3))
            ttk.Button(
                wol_frame,
                text=f"⚡ Send Wake-on-LAN (WoL) to {dev.mac}",
                style="Accent.TButton",
                command=lambda d=dev: self._send_wol_to_device(d),
            ).pack(fill=tk.X)

        urls = dev.web_urls()
        if urls:
            ttk.Label(
                self.web_buttons_container,
                text=f"Open ports ({len(urls)}) — click to launch:",
                foreground="#444444",
            ).pack(anchor=tk.W, pady=(0, 4))

            # Scrollable canvas + 2-column grid when >2 ports so all ports are visible and accessible
            canvas_frame = ttk.Frame(self.web_buttons_container)
            canvas_frame.pack(fill=tk.BOTH, expand=True)

            canvas = tk.Canvas(
                canvas_frame,
                borderwidth=0,
                highlightthickness=0,
                height=150,
            )
            scrollbar = ttk.Scrollbar(
                canvas_frame, orient=tk.VERTICAL, command=canvas.yview
            )
            ports_inner = ttk.Frame(canvas)

            ports_inner.bind(
                "<Configure>",
                lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
            )
            canvas_window = canvas.create_window(
                (0, 0), window=ports_inner, anchor="nw"
            )
            canvas.bind(
                "<Configure>",
                lambda e: canvas.itemconfigure(canvas_window, width=e.width),
            )
            canvas.configure(yscrollcommand=scrollbar.set)

            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            if len(urls) > 4:
                scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

            cols = 2 if len(urls) > 2 else 1
            for col_idx in range(cols):
                ports_inner.columnconfigure(col_idx, weight=1)

            for idx, (port, url) in enumerate(urls):
                label_text = self._format_port_button_label(port, url, compact=(cols == 2))
                btn = ttk.Button(
                    ports_inner,
                    text=label_text,
                    style="Web.TButton",
                    command=lambda ip=dev.ip, p=port, u=url: self._open_port_action(
                        ip, p, u
                    ),
                )
                r, c = divmod(idx, cols)
                pad_x = (0, 3) if (cols == 2 and c == 0) else ((3, 0) if cols == 2 else (0, 0))
                btn.grid(row=r, column=c, sticky="ew", padx=pad_x, pady=2)
        elif dev.ip:
            ttk.Label(
                self.web_buttons_container,
                text="No open ports detected in last scan.\nYou can still try opening HTTP/HTTPS directly:",
                foreground="#666666",
                wraplength=280,
            ).pack(anchor=tk.W, pady=(0, 6))

        if dev.ip:
            direct_frame = ttk.Frame(self.web_buttons_container)
            direct_frame.pack(fill=tk.X, pady=(6, 0))
            direct_frame.columnconfigure(0, weight=1)
            direct_frame.columnconfigure(1, weight=1)
            ttk.Button(
                direct_frame,
                text=f"🌐 http://{dev.ip}",
                command=lambda ip=dev.ip: webbrowser.open(f"http://{ip}"),
            ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
            ttk.Button(
                direct_frame,
                text=f"🔒 https://{dev.ip}",
                command=lambda ip=dev.ip: webbrowser.open(f"https://{ip}"),
            ).grid(row=0, column=1, sticky="ew", padx=(3, 0))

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
        menu.tk_popup(event.x_root, event.y_root)

    def _send_wol_selected_device(self) -> None:
        if not self._selected_mac:
            return
        dev = self.db.devices.get(self._selected_mac)
        if dev is not None:
            self._send_wol_to_device(dev)

    def _send_wol_to_device(self, dev: Device) -> None:
        try:
            targets = send_wol_magic_packet(
                mac=dev.mac,
                ip_hint=dev.ip,
                subnet_hint=self.subnet_var.get().strip(),
            )
            targets_str = ", ".join(targets)
            self.status_var.set(
                f"⚡ Sent Wake-on-LAN magic packet to {dev.display_name} [{dev.mac}] via {targets_str}"
            )
        except Exception as exc:
            messagebox.showerror(
                "Wake-on-LAN Error",
                f"Failed to send Wake-on-LAN packet to {dev.mac}:\n{exc}",
                parent=self.root,
            )

    # ------------------------------------------------------------------
    # CRUD & Alert Acknowledgement Actions
    # ------------------------------------------------------------------

    def _prepare_new_device_form(self) -> None:
        self._selected_mac = None
        self.tree.selection_remove(self.tree.selection())
        self.edit_name_var.set("")
        self.edit_mac_var.set("")
        self.edit_vendor_var.set("—")
        self.edit_ip_var.set("")
        self.edit_hostname_var.set("—")
        self.edit_dhcp_var.set("No")
        self.edit_dhcp_label.configure(foreground="#555555")
        self.edit_notes_var.set("")
        self.edit_saved_var.set(True)
        self.wol_btn.configure(state=tk.DISABLED)
        self._render_web_buttons(None)
        self.name_entry.focus_set()

    def _save_device_from_form(self) -> None:
        raw_mac = self.edit_mac_var.get().strip()
        name = self.edit_name_var.get().strip()
        ip = self.edit_ip_var.get().strip()
        notes = self.edit_notes_var.get().strip()
        saved = self.edit_saved_var.get()

        if not is_valid_mac(raw_mac):
            messagebox.showerror(
                "Invalid MAC Address",
                "Please enter a valid 6-byte MAC address (e.g., AA:BB:CC:DD:EE:FF or AA-BB-CC-DD-EE-FF).",
                parent=self.root,
            )
            return

        if not name:
            messagebox.showwarning(
                "Device Name Required",
                "Please enter a Device Name to identify this device in the database.",
                parent=self.root,
            )
            self.name_entry.focus_set()
            return

        if ip:
            try:
                ipaddress.IPv4Address(ip)
            except ValueError:
                messagebox.showerror(
                    "Invalid IP Address",
                    f"'{ip}' is not a valid IPv4 address.",
                    parent=self.root,
                )
                return

        dev = self.db.upsert_manual_device(
            mac=raw_mac,
            name=name,
            ip=ip,
            notes=notes,
            saved=saved,
        )
        self._selected_mac = dev.mac
        self._refresh_device_table()
        self._refresh_history_table()
        self._populate_form(dev)
        self._render_web_buttons(dev)
        self.status_var.set(f"Saved device '{dev.display_name}' [{dev.mac}]")

    def _delete_selected_device(self) -> None:
        raw_mac = self.edit_mac_var.get().strip()
        if not is_valid_mac(raw_mac):
            return
        norm_mac = normalize_mac(raw_mac)
        dev = self.db.devices.get(norm_mac)
        if dev is None:
            return
        if not messagebox.askyesno(
            "Delete Device",
            f"Remove '{dev.display_name}' ({norm_mac}) from the database?",
            parent=self.root,
        ):
            return
        self.db.delete_device(norm_mac)
        self._selected_mac = None
        self._prepare_new_device_form()
        self._refresh_device_table()
        self._refresh_history_table()
        self.status_var.set(f"Deleted device {norm_mac}")

    def _acknowledge_selected(self) -> None:
        if not self._selected_mac:
            return
        self.db.acknowledge_device_change(self._selected_mac)
        self._refresh_device_table()

    def _acknowledge_all(self) -> None:
        self.db.acknowledge_all_changes()
        self._refresh_device_table()
        self.status_var.set("All parameter change alerts acknowledged.")

    def _clear_history(self) -> None:
        if not messagebox.askyesno(
            "Clear Change History",
            "Clear all entries in the Parameter Change History log?",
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

        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Basic Device Data",
            defaultextension=".csv",
            initialfile="devices_export.csv",
            filetypes=[
                ("CSV File (*.csv)", "*.csv"),
                ("JSON File (*.json)", "*.json"),
            ],
        )
        if not file_path:
            return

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
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title="Import Basic Device Data",
            filetypes=[
                ("Supported Files (*.csv;*.json)", "*.csv *.json"),
                ("CSV File (*.csv)", "*.csv"),
                ("JSON File (*.json)", "*.json"),
                ("All Files (*.*)", "*.*"),
            ],
        )
        if not file_path:
            return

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
    # Network Scanning & Background Monitoring
    # ------------------------------------------------------------------

    def start_network_scan(self) -> None:
        if self._is_scanning:
            return
        subnet = self.subnet_var.get().strip()
        if subnet:
            try:
                ipaddress.IPv4Network(subnet, strict=False)
            except ValueError:
                messagebox.showerror(
                    "Invalid Subnet",
                    f"'{subnet}' is not a valid IPv4 network (example: 192.168.1.0/24).",
                    parent=self.root,
                )
                return

        self.db.settings.subnet = subnet
        self.db.save()

        self._is_scanning = True
        self._cancel_scan = False
        self.scan_btn.configure(state=tk.DISABLED, text="⏳ Scanning...")
        self.progress_var.set(0.02)

        ports = list(self.db.settings.ports)
        known_ips = [d.ip for d in self.db.devices.values() if d.ip]

        threading.Thread(
            target=self._scan_worker,
            args=(subnet, ports, known_ips),
            daemon=True,
        ).start()

    def _scan_worker(
        self, subnet: str, ports: list[int], known_ips: list[str]
    ) -> None:
        def on_progress(msg: str, frac: float) -> None:
            self.root.after(0, self._update_scan_progress, msg, frac)

        try:
            results = scan_network(
                subnet_str=subnet,
                ports=ports,
                known_ips=known_ips,
                progress_callback=on_progress,
                cancel_check=lambda: self._cancel_scan,
            )
            self.root.after(0, self._on_scan_complete, results)
        except Exception as exc:
            self.root.after(0, self._on_scan_error, str(exc))

    def _update_scan_progress(self, msg: str, frac: float) -> None:
        self.status_var.set(msg)
        self.progress_var.set(max(0.0, min(1.0, frac)))

    def _on_scan_complete(self, results: list[dict]) -> None:
        self._is_scanning = False
        self.scan_btn.configure(state=tk.NORMAL, text="🔍 Scan Network Now")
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
                f"Scan complete: {len(results)} online, {len(new_events)} parameter change(s) detected!"
            )
            self._notify_changes(new_events)
        else:
            self.status_var.set(
                f"Scan complete: {len(results)} active devices (no parameter changes)."
            )

    def _on_scan_error(self, err_msg: str) -> None:
        self._is_scanning = False
        self.scan_btn.configure(state=tk.NORMAL, text="🔍 Scan Network Now")
        self.progress_var.set(0.0)
        self.status_var.set(f"Scan failed: {err_msg}")

    def _rescan_selected_device(self) -> None:
        if not self._selected_mac or self._is_scanning:
            return
        dev = self.db.devices.get(self._selected_mac)
        if dev is None or not dev.ip:
            messagebox.showinfo(
                "No IP Address",
                "This device does not have a known IP address yet. Run a full network scan first.",
                parent=self.root,
            )
            return

        ip = dev.ip
        mac = dev.mac
        ports = list(self.db.settings.ports)
        self.status_var.set(f"Rescanning {dev.display_name} ({ip})...")

        def worker() -> None:
            alive = _ping_host(ip, timeout_ms=400)
            open_ports = scan_device_ports(ip, ports, timeout=0.35)
            dhcp_servers = detect_dhcp_servers(local_ip=self.local_ip)
            is_online = alive or bool(open_ports)
            is_dhcp = ip in dhcp_servers
            self.root.after(
                0,
                self._on_single_rescan_done,
                mac,
                ip,
                is_online,
                open_ports,
                is_dhcp,
            )

        threading.Thread(target=worker, daemon=True).start()

    def _on_single_rescan_done(
        self,
        mac: str,
        ip: str,
        is_online: bool,
        open_ports: list[int],
        is_dhcp: bool = False,
    ) -> None:
        dev = self.db.devices.get(mac)
        if dev is None:
            return

        # Build a synthetic scan list preserving other online devices so we can reuse change detection
        synthetic: list[dict] = []
        for other_mac, other_dev in self.db.devices.items():
            if other_mac == mac:
                if is_online:
                    synthetic.append(
                        {
                            "mac": mac,
                            "ip": ip,
                            "hostname": dev.hostname,
                            "open_ports": open_ports,
                            "is_dhcp_server": is_dhcp,
                        }
                    )
            elif other_dev.online:
                synthetic.append(
                    {
                        "mac": other_mac,
                        "ip": other_dev.ip,
                        "hostname": other_dev.hostname,
                        "open_ports": other_dev.open_ports,
                        "is_dhcp_server": other_dev.is_dhcp_server,
                    }
                )

        events = self.db.apply_scan_results(synthetic)
        self._refresh_device_table()
        self._refresh_history_table()
        updated = self.db.devices.get(mac)
        if updated:
            self._populate_form(updated)
            self._render_web_buttons(updated)
        ports_str = ", ".join(map(str, open_ports)) if open_ports else "none"
        self.status_var.set(
            f"Rescanned {ip}: {'Online' if is_online else 'Offline'} (Open ports: {ports_str})"
        )
        if events:
            self._notify_changes(events)

    # ------------------------------------------------------------------
    # Settings, Ports Dialog & Toast Notifications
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
        parsed: list[int] = []
        for part in res.replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            try:
                val = int(part)
                if 1 <= val <= 65535:
                    parsed.append(val)
            except ValueError:
                pass
        if not parsed:
            messagebox.showwarning(
                "Invalid Ports",
                "No valid port numbers (1-65535) were entered. Keeping previous configuration.",
                parent=self.root,
            )
            return
        self.db.settings.ports = sorted(set(parsed))
        self.db.save()
        self.status_var.set(
            f"Updated scanned ports ({len(self.db.settings.ports)} ports): {', '.join(map(str, self.db.settings.ports))}"
        )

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
            self.start_network_scan()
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
        self._cancel_scan = True
        self._sync_settings_from_ui()
        self.db.save()
        self.root.destroy()


def run_app() -> None:
    """Entry point to launch the Windows 11 Network Device Monitor GUI."""
    enable_high_dpi()
    root = tk.Tk()
    DeviceMonitorApp(root)
    root.mainloop()


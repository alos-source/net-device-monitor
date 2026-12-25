"""Settings view: environment profiles, scanning/ports, import/export, and global prefs."""

from __future__ import annotations

import os
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..build_info import get_build_info, is_temporary_environment
from ..database import (
    _slugify_env_name,
    add_environment_profile,
    delete_environment_profile,
    list_environment_names,
    rename_environment_profile,
)
from ..i18n import LANGUAGE_MODES
from ..notifier import send_windows_toast
from ..theme import THEME_MODES

INTERVAL_OPTIONS: dict[str, int] = {
    "1 min": 60,
    "2 min": 120,
    "5 min": 300,
    "10 min": 600,
    "15 min": 900,
    "30 min": 1800,
}


class SettingsViewMixin:
    """View mixin for Environment, Scanning, Data Management, and Global App Settings."""

    def _build_settings_view(self) -> None:
        view = ttk.Frame(self.content_host)
        view.grid(row=0, column=0, sticky="nsew")
        view.rowconfigure(1, weight=1)
        view.columnconfigure(0, weight=1)
        self._views["settings"] = view

        ttk.Label(view, text=self._t("settings.title"), style="PageTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )

        # Vertically scrollable Win11 Settings container (auto-hiding scrollbar)
        scroll_host = ttk.Frame(view)
        scroll_host.grid(row=1, column=0, sticky="nsew")
        scroll_host.rowconfigure(0, weight=1)
        scroll_host.columnconfigure(0, weight=1)

        self.settings_canvas = tk.Canvas(
            scroll_host,
            borderwidth=0,
            highlightthickness=0,
            bg=self._inspector_canvas_bg(),
        )
        self.settings_scrollbar = ttk.Scrollbar(
            scroll_host, orient=tk.VERTICAL, command=self.settings_canvas.yview
        )
        self.settings_canvas.configure(yscrollcommand=self.settings_scrollbar.set)
        self.settings_canvas.grid(row=0, column=0, sticky="nsew")

        stack = ttk.Frame(self.settings_canvas)
        self._settings_stack = stack
        self._settings_window_id = self.settings_canvas.create_window(
            (0, 0), window=stack, anchor="nw"
        )
        self._settings_desc_labels: list[ttk.Label] = []

        def _sync_settings_scroll(_event: object = None) -> None:
            if not hasattr(self, "settings_canvas") or not self.settings_canvas.winfo_exists():
                return
            canvas_w = self.settings_canvas.winfo_width()
            if canvas_w > 1:
                max_w = int(round(980 * self._dpi_scale()))
                target_w = min(canvas_w, max_w)
                self.settings_canvas.itemconfigure(self._settings_window_id, width=target_w)
                wrap_px = max(220, target_w - int(round(280 * self._dpi_scale())))
                for lbl in self._settings_desc_labels:
                    if lbl.winfo_exists():
                        lbl.configure(wraplength=wrap_px)
            bbox = self.settings_canvas.bbox("all")
            if bbox:
                self.settings_canvas.configure(scrollregion=bbox)
                content_h = bbox[3] - bbox[1]
                canvas_h = self.settings_canvas.winfo_height()
                if canvas_h > 1 and content_h > canvas_h + 2:
                    self.settings_scrollbar.grid(row=0, column=1, sticky="ns")
                else:
                    self.settings_scrollbar.grid_remove()
                    self.settings_canvas.yview_moveto(0.0)

        stack.bind("<Configure>", _sync_settings_scroll)
        self.settings_canvas.bind("<Configure>", _sync_settings_scroll)

        def _on_settings_mousewheel(event: tk.Event) -> None:
            if not self.settings_scrollbar.winfo_ismapped():
                return
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
            if delta:
                self.settings_canvas.yview_scroll(delta, "units")

        scroll_host.bind(
            "<Enter>",
            lambda _e: self.settings_canvas.bind_all("<MouseWheel>", _on_settings_mousewheel),
        )
        scroll_host.bind(
            "<Leave>",
            lambda _e: self.settings_canvas.unbind_all("<MouseWheel>"),
        )

        # Card 1: Active Network Environment (Profile management & cleanup)
        self._settings_env_card_var = tk.StringVar(
            value=self._t("settings.card_env", env=self._active_environment)
        )
        env_outer, env_card = self._create_surface_card(
            stack, title_var=self._settings_env_card_var, padding=14
        )
        env_outer.pack(fill=tk.X, pady=(0, 12))

        env_row = ttk.Frame(env_card, style="CardBody.TFrame")
        env_row.pack(fill=tk.X, pady=(0, 10))
        env_row.columnconfigure(0, weight=1)
        env_meta = ttk.Frame(env_row, style="CardBody.TFrame")
        env_meta.grid(row=0, column=0, sticky="w", padx=(0, 12))
        self._settings_env_meta = env_meta
        ttk.Label(env_meta, text=self._t("settings.env_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        env_desc = self._t("settings.env_desc")
        if os.environ.get("DEVICE_MONITOR_ENV", "").strip():
            env_desc += self._t("settings.env_override_note")
        env_desc_lbl = ttk.Label(
            env_meta, text=env_desc, style="CardMuted.TLabel", justify=tk.LEFT
        )
        env_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(env_desc_lbl)

        env_controls = ttk.Frame(env_row, style="CardBody.TFrame")
        env_controls.grid(row=0, column=1, sticky="e")
        self._settings_env_controls = env_controls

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
        ttk.Button(
            prune_row,
            text=self._t("settings.prune_btn"),
            style="Secondary.TButton",
            command=self._prune_offline_unsaved_devices,
        ).pack(side=tk.RIGHT, padx=(12, 0))
        prune_meta = ttk.Frame(prune_row, style="CardBody.TFrame")
        prune_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(prune_meta, text=self._t("settings.prune_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        prune_desc_lbl = ttk.Label(
            prune_meta,
            text=self._t("settings.prune_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        prune_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(prune_desc_lbl)

        ttk.Separator(env_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        cleanup_row = ttk.Frame(env_card, style="CardBody.TFrame")
        cleanup_row.pack(fill=tk.X)
        ttk.Button(
            cleanup_row,
            text=self._t("settings.cleanup_btn"),
            style="Secondary.TButton",
            command=self._cleanup_current_environment,
        ).pack(side=tk.RIGHT, padx=(12, 0))
        cleanup_meta = ttk.Frame(cleanup_row, style="CardBody.TFrame")
        cleanup_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(cleanup_meta, text=self._t("settings.cleanup_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        cleanup_desc_lbl = ttk.Label(
            cleanup_meta,
            text=self._t("settings.cleanup_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        cleanup_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(cleanup_desc_lbl)

        # Card 2: Environment-Specific Settings (Ports, Auto-Scan, Import/Export)
        self._settings_env_settings_card_var = tk.StringVar(
            value=self._t("settings.card_env_settings", env=self._active_environment)
        )
        scan_outer, scan_card = self._create_surface_card(
            stack, title_var=self._settings_env_settings_card_var, padding=14
        )
        scan_outer.pack(fill=tk.X, pady=(0, 12))

        ports_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        ports_row.pack(fill=tk.X, pady=(0, 4))
        ports_row.columnconfigure(0, weight=1)

        ports_meta = ttk.Frame(ports_row, style="CardBody.TFrame")
        ports_meta.grid(row=0, column=0, sticky="w", padx=(0, 12))
        self._settings_ports_meta = ports_meta
        ttk.Label(ports_meta, text=self._t("settings.ports_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        ports_desc_lbl = ttk.Label(
            ports_meta,
            text=self._t("settings.ports_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        ports_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(ports_desc_lbl)

        ports_controls = ttk.Frame(ports_row, style="CardBody.TFrame")
        ports_controls.grid(row=0, column=1, sticky="ew")
        ports_controls.columnconfigure(0, weight=1)
        self._settings_ports_controls = ports_controls

        self.ports_var = tk.StringVar(
            value=", ".join(map(str, self.db.settings.ports))
        )
        self.ports_var.trace_add("write", lambda *_: self.ports_error_var.set(""))
        ttk.Entry(
            ports_controls, textvariable=self.ports_var, style="Mono.TEntry", width=30
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(
            ports_controls,
            text=self._t("settings.apply_ports"),
            style="Primary.TButton",
            command=self._apply_ports_from_settings,
        ).grid(row=0, column=1)

        self.ports_error_var = tk.StringVar(value="")
        ttk.Label(
            scan_card, textvariable=self.ports_error_var, style="CardError.TLabel"
        ).pack(anchor=tk.W, pady=(0, 8))

        ttk.Separator(scan_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(2, 10))

        auto_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        auto_row.pack(fill=tk.X, pady=(0, 10))
        auto_ctrl = ttk.Frame(auto_row, style="CardBody.TFrame")
        auto_ctrl.pack(side=tk.RIGHT, padx=(12, 0))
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

        auto_meta = ttk.Frame(auto_row, style="CardBody.TFrame")
        auto_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(auto_meta, text=self._t("settings.autoscan_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        auto_desc_lbl = ttk.Label(
            auto_meta,
            text=self._t("settings.autoscan_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        auto_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(auto_desc_lbl)

        ttk.Separator(scan_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        ext_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        ext_row.pack(fill=tk.X, pady=(0, 10))
        self.extended_discovery_var = tk.BooleanVar(
            value=self.db.settings.extended_discovery
        )
        ttk.Checkbutton(
            ext_row,
            text=self._t("settings.enabled"),
            variable=self.extended_discovery_var,
            style="Card.TCheckbutton",
            command=self._on_settings_changed,
        ).pack(side=tk.RIGHT, padx=(12, 0))

        ext_meta = ttk.Frame(ext_row, style="CardBody.TFrame")
        ext_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(
            ext_meta, text=self._t("settings.ext_disc_title"), style="CardBold.TLabel"
        ).pack(anchor=tk.W)
        ext_desc_lbl = ttk.Label(
            ext_meta,
            text=self._t("settings.ext_disc_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        ext_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(ext_desc_lbl)

        ttk.Separator(scan_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        io_row = ttk.Frame(scan_card, style="CardBody.TFrame")
        io_row.pack(fill=tk.X)
        io_btns = ttk.Frame(io_row, style="CardBody.TFrame")
        io_btns.pack(side=tk.RIGHT, padx=(12, 0))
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

        io_meta = ttk.Frame(io_row, style="CardBody.TFrame")
        io_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(io_meta, text=self._t("settings.io_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        io_desc_lbl = ttk.Label(
            io_meta,
            text=self._t("settings.io_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        io_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(io_desc_lbl)

        # Card 3: Global App Settings (Theme, Language & Notifications — shared across all environments)
        global_outer, global_card = self._create_surface_card(
            stack, title=self._t("settings.card_global"), padding=14
        )
        global_outer.pack(fill=tk.X, pady=(0, 8))

        theme_row = ttk.Frame(global_card, style="CardBody.TFrame")
        theme_row.pack(fill=tk.X, pady=(0, 10))
        self.theme_var = tk.StringVar(value=self._theme_mode)
        theme_cb = ttk.Combobox(
            theme_row,
            textvariable=self.theme_var,
            values=list(THEME_MODES),
            width=12,
            state="readonly",
        )
        theme_cb.pack(side=tk.RIGHT, padx=(12, 0))
        theme_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_theme_changed())

        theme_meta = ttk.Frame(theme_row, style="CardBody.TFrame")
        theme_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(theme_meta, text=self._t("settings.theme_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        theme_desc_lbl = ttk.Label(
            theme_meta,
            text=self._t("settings.theme_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        theme_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(theme_desc_lbl)

        ttk.Separator(global_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        lang_row = ttk.Frame(global_card, style="CardBody.TFrame")
        lang_row.pack(fill=tk.X, pady=(0, 10))
        self.lang_var = tk.StringVar(value=self._language_mode)
        lang_cb = ttk.Combobox(
            lang_row,
            textvariable=self.lang_var,
            values=list(LANGUAGE_MODES),
            width=12,
            state="readonly",
        )
        lang_cb.pack(side=tk.RIGHT, padx=(12, 0))
        lang_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_language_changed())

        lang_meta = ttk.Frame(lang_row, style="CardBody.TFrame")
        lang_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(lang_meta, text=self._t("settings.lang_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        lang_desc_lbl = ttk.Label(
            lang_meta,
            text=self._t("settings.lang_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        lang_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(lang_desc_lbl)

        ttk.Separator(global_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 10))

        notif_row = ttk.Frame(global_card, style="CardBody.TFrame")
        notif_row.pack(fill=tk.X)
        notif_ctrl = ttk.Frame(notif_row, style="CardBody.TFrame")
        notif_ctrl.pack(side=tk.RIGHT, padx=(12, 0))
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

        notif_meta = ttk.Frame(notif_row, style="CardBody.TFrame")
        notif_meta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(notif_meta, text=self._t("settings.toast_title"), style="CardBold.TLabel").pack(
            anchor=tk.W
        )
        notif_desc_lbl = ttk.Label(
            notif_meta,
            text=self._t("settings.toast_desc"),
            style="CardMuted.TLabel",
            justify=tk.LEFT,
        )
        notif_desc_lbl.pack(anchor=tk.W)
        self._settings_desc_labels.append(notif_desc_lbl)

        self._sync_environment_controls()

    def _apply_settings_responsive_layout(self, compact: bool) -> None:
        """Stack wide Settings controls below their labels on narrow window widths."""
        if not hasattr(self, "_settings_env_controls"):
            return
        if compact:
            self._settings_env_meta.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            self._settings_env_controls.grid_configure(
                row=1, column=0, columnspan=2, sticky="w", pady=(8, 0)
            )
            self._settings_ports_meta.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            self._settings_ports_controls.grid_configure(
                row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0)
            )
        else:
            self._settings_env_meta.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            self._settings_env_controls.grid_configure(
                row=0, column=1, columnspan=1, sticky="e", pady=(0, 0)
            )
            self._settings_ports_meta.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            self._settings_ports_controls.grid_configure(
                row=0, column=1, columnspan=1, sticky="ew", pady=(0, 0)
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


    def _export_devices_dialog(self) -> None:
        if not self.db.devices:
            messagebox.showinfo(
                self._t("dlg.export_empty_title"),
                self._t("dlg.export_empty_msg"),
                parent=self.root,
            )
            return

        has_unsaved = any(not d.saved for d in self.db.devices.values())
        has_saved = any(d.saved for d in self.db.devices.values())
        saved_only = False
        if has_saved and has_unsaved:
            ans = messagebox.askyesnocancel(
                self._t("dlg.export_scope_title"),
                self._t("dlg.export_scope_msg"),
                parent=self.root,
            )
            if ans is None:
                return
            saved_only = bool(ans)

        initial_dir = self.db.settings.last_export_dir
        if not initial_dir or not Path(initial_dir).is_dir():
            initial_dir = None
        env_slug = _slugify_env_name(self._active_environment)
        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title=self._t("dlg.export_title", env=self._active_environment),
            initialdir=initial_dir,
            defaultextension=".csv",
            initialfile=f"devices_{env_slug}_export.csv",
            filetypes=[
                ("CSV (*.csv)", "*.csv"),
                ("JSON (*.json)", "*.json"),
            ],
        )
        if not file_path:
            return

        self.db.settings.last_export_dir = str(Path(file_path).parent)
        self.db.save()

        try:
            count = self.db.export_basic_devices(file_path, saved_only=saved_only)
            self.status_var.set(self._t("status.exported", count=count, path=file_path))
            messagebox.showinfo(
                self._t("dlg.export_ok_title"),
                self._t("dlg.export_ok_msg", count=count, path=file_path),
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                self._t("dlg.export_err_title"),
                self._t("dlg.export_err_msg", err=exc),
                parent=self.root,
            )


    def _import_devices_dialog(self) -> None:
        initial_dir = self.db.settings.last_import_dir
        if not initial_dir or not Path(initial_dir).is_dir():
            initial_dir = None
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title=self._t("dlg.import_title", env=self._active_environment),
            initialdir=initial_dir,
            filetypes=[
                ("CSV / JSON (*.csv;*.json)", "*.csv *.json"),
                ("CSV (*.csv)", "*.csv"),
                ("JSON (*.json)", "*.json"),
                ("*.*", "*.*"),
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
                self._t("status.imported", added=added, updated=updated)
            )
            messagebox.showinfo(
                self._t("dlg.import_ok_title"),
                self._t("dlg.import_ok_msg", added=added, updated=updated),
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                self._t("dlg.import_err_title"),
                self._t("dlg.import_err_msg", path=file_path, err=exc),
                parent=self.root,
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


    def _on_settings_changed(self) -> None:
        self._sync_settings_from_ui()
        self.db.save()
        self._schedule_auto_scan_if_enabled()


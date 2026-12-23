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
        env_slug = _slugify_env_name(self._active_environment)
        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title=f"Export Device Data ({self._active_environment})",
            initialdir=initial_dir,
            defaultextension=".csv",
            initialfile=f"devices_{env_slug}_export.csv",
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


"""About view: build & runtime traceability, folder shortcuts, and keyboard shortcuts."""

from __future__ import annotations

import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import webbrowser

from ..build_info import get_resource_dir

REPO_URL = "https://github.com/alos-source/net-device-monitor"


class AboutViewMixin:
    """View mixin for the About & System Info traceability screen."""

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

        ttk.Separator(info_card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(12, 10))

        legal_row = ttk.Frame(info_card, style="CardBody.TFrame")
        legal_row.pack(fill=tk.X)
        ttk.Label(
            legal_row,
            text=self._t("about.license_summary"),
            style="CardMuted.TLabel",
        ).pack(side=tk.LEFT)

        ttk.Button(
            legal_row,
            text=self._t("about.source_repo"),
            style="Secondary.TButton",
            command=self._open_source_repo,
        ).pack(side=tk.RIGHT)
        ttk.Button(
            legal_row,
            text=self._t("about.view_license"),
            style="Secondary.TButton",
            command=self._show_license_dialog,
        ).pack(side=tk.RIGHT, padx=(0, 8))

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

    def _open_source_repo(self) -> None:
        webbrowser.open(REPO_URL)

    def _read_license_text(self) -> str:
        license_path = get_resource_dir() / "LICENSE"
        if license_path.is_file():
            try:
                return license_path.read_text(encoding="utf-8")
            except OSError:
                pass
        return (
            "MIT License\n\n"
            "Copyright (c) 2026 alos-source\n\n"
            f"Source: {REPO_URL}\n"
        )

    def _show_license_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("about.license_title"))
        dlg.transient(self.root)
        dlg.geometry("580x420")
        dlg.configure(bg=self._palette["bg"])

        body = ttk.Frame(dlg, padding=16)
        body.pack(fill=tk.BOTH, expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        txt = tk.Text(
            body,
            wrap=tk.WORD,
            font=self.font_mono,
            relief=tk.FLAT,
            bg=self._palette["surface"],
            fg=self._palette["fg"],
            padx=10,
            pady=10,
        )
        scroll = ttk.Scrollbar(body, orient=tk.VERTICAL, command=txt.yview)
        txt.configure(yscrollcommand=scroll.set)
        txt.insert("1.0", self._read_license_text())
        txt.configure(state=tk.DISABLED)
        txt.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        ttk.Button(
            body,
            text=self._t("about.close"),
            style="Primary.TButton",
            command=dlg.destroy,
        ).grid(row=1, column=0, columnspan=2, sticky="e", pady=(12, 0))


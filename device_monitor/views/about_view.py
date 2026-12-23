"""About view: build & runtime traceability, folder shortcuts, and keyboard shortcuts."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.request
import webbrowser

from ..build_info import get_resource_dir

REPO_URL = "https://github.com/alos-source/net-device-monitor"
RELEASES_API_URL = "https://api.github.com/repos/alos-source/net-device-monitor/releases/latest"


def parse_version_tuple(raw: str) -> tuple[int, ...]:
    """Parse a version tag like 'v0.5.0' or '1.2.3-rc1' into an integer tuple."""
    cleaned = (raw or "").strip().lstrip("vV")
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    parts: list[int] = []
    for token in core.split("."):
        if token.isdigit():
            parts.append(int(token))
        else:
            break
    return tuple(parts) if parts else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if `latest` represents a strictly higher SemVer than `current`."""
    lat = list(parse_version_tuple(latest))
    cur = list(parse_version_tuple(current))
    max_len = max(len(lat), len(cur))
    lat.extend([0] * (max_len - len(lat)))
    cur.extend([0] * (max_len - len(cur)))
    return tuple(lat) > tuple(cur)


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
        self.check_updates_btn = ttk.Button(
            legal_row,
            text=self._t("about.check_updates"),
            style="Secondary.TButton",
            command=self._check_for_updates_async,
        )
        self.check_updates_btn.pack(side=tk.RIGHT, padx=(0, 8))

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

    def _check_for_updates_async(self) -> None:
        if hasattr(self, "check_updates_btn"):
            self.check_updates_btn.configure(
                state=tk.DISABLED, text=self._t("about.checking_updates")
            )

        def worker() -> None:
            try:
                req = urllib.request.Request(
                    RELEASES_API_URL,
                    headers={"User-Agent": f"NetworkDeviceMonitor/{self.build_info.version}"},
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                tag = str(payload.get("tag_name", "")).strip()
                html_url = str(payload.get("html_url") or f"{REPO_URL}/releases").strip()
                self._run_on_ui(self._on_update_check_done, tag, html_url, None)
            except Exception as exc:
                self._run_on_ui(self._on_update_check_done, "", "", str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_check_done(
        self, latest_tag: str, release_url: str, error: str | None
    ) -> None:
        if hasattr(self, "check_updates_btn") and self.check_updates_btn.winfo_exists():
            self.check_updates_btn.configure(
                state=tk.NORMAL, text=self._t("about.check_updates")
            )
        if error:
            messagebox.showwarning(
                self._t("about.update_title"),
                self._t("about.update_error", err=error),
                parent=self.root,
            )
            return
        current = self.build_info.version
        latest_clean = latest_tag.lstrip("vV")
        if latest_clean and is_newer_version(latest_clean, current):
            if messagebox.askyesno(
                self._t("about.update_title"),
                self._t("about.update_available", latest=latest_clean, current=current),
                parent=self.root,
            ):
                webbrowser.open(release_url or f"{REPO_URL}/releases")
        else:
            messagebox.showinfo(
                self._t("about.update_title"),
                self._t("about.update_latest", current=current),
                parent=self.root,
            )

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


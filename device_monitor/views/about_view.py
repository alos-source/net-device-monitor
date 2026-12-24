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
        view.rowconfigure(1, weight=1)
        view.columnconfigure(0, weight=1)
        self._views["about"] = view

        header = ttk.Frame(view)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(
            header, text=self._t("about.title"), style="PageTitle.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            header,
            text=f"v{self.build_info.version}",
            style="VersionPill.TLabel",
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Vertically scrollable About body so Keyboard Shortcuts never clip on short windows
        scroll_host = ttk.Frame(view)
        scroll_host.grid(row=1, column=0, sticky="nsew")
        scroll_host.rowconfigure(0, weight=1)
        scroll_host.columnconfigure(0, weight=1)

        self.about_canvas = tk.Canvas(
            scroll_host,
            borderwidth=0,
            highlightthickness=0,
            bg=self._inspector_canvas_bg(),
        )
        self.about_scrollbar = ttk.Scrollbar(
            scroll_host, orient=tk.VERTICAL, command=self.about_canvas.yview
        )
        self.about_canvas.configure(yscrollcommand=self.about_scrollbar.set)
        self.about_canvas.grid(row=0, column=0, sticky="nsew")

        about_stack = ttk.Frame(self.about_canvas)
        self._about_window_id = self.about_canvas.create_window(
            (0, 0), window=about_stack, anchor="nw"
        )

        def _sync_about_scroll(_event: object = None) -> None:
            if not hasattr(self, "about_canvas") or not self.about_canvas.winfo_exists():
                return
            canvas_w = self.about_canvas.winfo_width()
            if canvas_w > 1:
                self.about_canvas.itemconfigure(self._about_window_id, width=canvas_w)
            bbox = self.about_canvas.bbox("all")
            if bbox:
                self.about_canvas.configure(scrollregion=bbox)
                content_h = bbox[3] - bbox[1]
                canvas_h = self.about_canvas.winfo_height()
                if canvas_h > 1 and content_h > canvas_h + 2:
                    self.about_scrollbar.grid(row=0, column=1, sticky="ns")
                else:
                    self.about_scrollbar.grid_remove()
                    self.about_canvas.yview_moveto(0.0)

        about_stack.bind("<Configure>", _sync_about_scroll)
        self.about_canvas.bind("<Configure>", _sync_about_scroll)

        def _on_about_mousewheel(event: tk.Event) -> None:
            if not self.about_scrollbar.winfo_ismapped():
                return
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
            if delta:
                self.about_canvas.yview_scroll(delta, "units")

        scroll_host.bind(
            "<Enter>",
            lambda _e: self.about_canvas.bind_all("<MouseWheel>", _on_about_mousewheel),
        )
        scroll_host.bind(
            "<Leave>",
            lambda _e: self.about_canvas.unbind_all("<MouseWheel>"),
        )

        info_outer, info_card = self._create_surface_card(
            about_stack, title=self._t("about.card"), padding=14
        )
        info_outer.pack(fill=tk.X, pady=(0, 12))

        text_wrap = ttk.Frame(info_card, style="CardBody.TFrame")
        text_wrap.pack(fill=tk.X, pady=(0, 12))
        text_wrap.columnconfigure(0, weight=1)

        self.system_info_text = tk.Text(
            text_wrap,
            height=9,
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
        legal_row.columnconfigure(0, weight=1)

        self._about_legal_label = ttk.Label(
            legal_row,
            text=self._t("about.license_summary"),
            style="CardMuted.TLabel",
        )
        self._about_legal_label.grid(row=0, column=0, sticky="w")

        legal_btns = ttk.Frame(legal_row, style="CardBody.TFrame")
        legal_btns.grid(row=0, column=1, sticky="e")
        self._about_legal_btns = legal_btns

        self.check_updates_btn = ttk.Button(
            legal_btns,
            text=self._t("about.check_updates"),
            style="Secondary.TButton",
            command=self._check_for_updates_async,
        )
        self.check_updates_btn.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            legal_btns,
            text=self._t("about.view_license"),
            style="Secondary.TButton",
            command=self._show_license_dialog,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            legal_btns,
            text=self._t("about.source_repo"),
            style="Secondary.TButton",
            command=self._open_source_repo,
        ).pack(side=tk.LEFT)

        # Keyboard Shortcuts reference card
        sc_outer, sc_card = self._create_surface_card(
            about_stack, title=self._t("about.shortcuts_card"), padding=14
        )
        sc_outer.pack(fill=tk.X, pady=(0, 8))
        sc_grid = ttk.Frame(sc_card, style="CardBody.TFrame")
        sc_grid.pack(fill=tk.X)
        shortcut_rows = (
            ("F5", self._t("shortcut.scan")),
            ("Shift+F5", self._t("shortcut.rescan")),
            ("Ctrl+F", self._t("shortcut.filter")),
            ("Ctrl+N", self._t("shortcut.new_device")),
            ("Ctrl+S", self._t("shortcut.save")),
            ("Ctrl+D", self._t("shortcut.toggle_details")),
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

    def _apply_about_responsive_layout(self, compact: bool) -> None:
        if not hasattr(self, "_about_legal_btns"):
            return
        if compact:
            self._about_legal_label.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            self._about_legal_btns.grid_configure(
                row=1, column=0, columnspan=2, sticky="w", pady=(8, 0)
            )
        else:
            self._about_legal_label.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            self._about_legal_btns.grid_configure(
                row=0, column=1, columnspan=1, sticky="e", pady=(0, 0)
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


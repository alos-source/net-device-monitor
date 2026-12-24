"""Windows 11 Fluent Light/Dark palettes, High-DPI, titlebar, and ttk styling."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

THEME_MODES: tuple[str, ...] = ("System", "Light", "Dark")

NAV_WIDTH_EXPANDED = 192
NAV_WIDTH_COLLAPSED = 64
STATUS_BAR_HEIGHT = 28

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


class ThemeMixin:
    """Mixin providing font resolution, ttk Fluent styles, and elevated surface cards."""

    def _resolve_fonts(self) -> tuple[str, str]:
        try:
            available = set(tkfont.families(self.root))  # type: ignore[attr-defined]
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
        style = ttk.Style(self.root)  # type: ignore[attr-defined]
        pal = self._palette  # type: ignore[attr-defined]

        if self._is_dark_mode:  # type: ignore[attr-defined]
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

        self.root.option_add("*Font", self.font_body)  # type: ignore[attr-defined]
        self.root.configure(bg=pal["bg"])  # type: ignore[attr-defined]

        if self._is_dark_mode:  # type: ignore[attr-defined]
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

        apply_windows_titlebar_theme(self.root, self._is_dark_mode)  # type: ignore[attr-defined]

    def _create_surface_card(
        self,
        parent: tk.Widget,
        title: str = "",
        padding: int = 16,
        title_var: tk.StringVar | None = None,
    ) -> tuple[tk.Frame, ttk.Frame]:
        """Create a Windows 11 elevated surface card with a 1px hairline border."""
        pal = self._palette  # type: ignore[attr-defined]
        outer = tk.Frame(
            parent,
            bg=pal["surface"],
            highlightthickness=1,
            highlightbackground=pal["border"],
            highlightcolor=pal["border"],
            bd=0,
        )
        self._surface_cards.append(outer)  # type: ignore[attr-defined]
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

    def _attach_tooltip(
        self,
        widget: tk.Widget,
        text_or_fn: object,
        delay_ms: int = 450,
    ) -> None:
        """Attach a lightweight theme-aware hover tooltip to `widget`."""
        state: dict[str, object] = {"after_id": None, "win": None}

        def _hide(_event: object = None) -> None:
            after_id = state.get("after_id")
            if after_id is not None:
                try:
                    widget.after_cancel(str(after_id))
                except Exception:
                    pass
                state["after_id"] = None
            win = state.get("win")
            if isinstance(win, tk.Toplevel):
                try:
                    win.destroy()
                except Exception:
                    pass
                state["win"] = None

        def _show() -> None:
            state["after_id"] = None
            try:
                if not widget.winfo_exists():
                    return
                tip_text = str(text_or_fn() if callable(text_or_fn) else text_or_fn).strip()
                if not tip_text:
                    return
                pal = self._palette  # type: ignore[attr-defined]
                win = tk.Toplevel(widget)
                win.wm_overrideredirect(True)
                try:
                    win.wm_attributes("-topmost", True)
                except Exception:
                    pass
                x = widget.winfo_rootx() + min(24, max(8, widget.winfo_width() // 2))
                y = widget.winfo_rooty() + widget.winfo_height() + 6
                win.wm_geometry(f"+{x}+{y}")
                frame = tk.Frame(
                    win,
                    bg=pal["surface"],
                    highlightthickness=1,
                    highlightbackground=pal["border"],
                    bd=0,
                )
                frame.pack()
                tk.Label(
                    frame,
                    text=tip_text,
                    bg=pal["surface"],
                    fg=pal["fg"],
                    font=self.font_small,
                    padx=8,
                    pady=4,
                    justify=tk.LEFT,
                ).pack()
                state["win"] = win
            except tk.TclError:
                _hide()

        def _schedule(_event: object = None) -> None:
            _hide()
            try:
                state["after_id"] = widget.after(delay_ms, _show)
            except tk.TclError:
                pass

        widget.bind("<Enter>", _schedule, add="+")
        widget.bind("<Leave>", _hide, add="+")
        widget.bind("<ButtonPress>", _hide, add="+")
        widget.bind("<Destroy>", _hide, add="+")

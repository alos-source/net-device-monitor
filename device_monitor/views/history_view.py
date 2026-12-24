"""History view: parameter change log table, filters, sorting, and export/copy."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from ..models import ChangeEvent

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


class HistoryViewMixin:
    """View mixin for the Parameter Change History & Alerts table."""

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
        hist_search_box = ttk.Frame(hist_filter_bar)
        hist_search_box.pack(side=tk.LEFT, padx=(0, 12))
        self.hist_search_entry = ttk.Entry(
            hist_search_box, textvariable=self.hist_search_var, width=24
        )
        self.hist_search_entry.pack(side=tk.LEFT)
        self.hist_clear_search_btn = ttk.Button(
            hist_search_box,
            text="✕",
            width=2,
            style="Secondary.TButton",
            command=lambda: self.hist_search_var.set(""),
        )
        self._attach_tooltip(self.hist_clear_search_btn, lambda: self._t("tip.clear_filter"))
        if self.hist_search_var.get():
            self.hist_clear_search_btn.pack(side=tk.LEFT, padx=(2, 0))

        ttk.Label(hist_filter_bar, text=self._t("history.type")).pack(side=tk.LEFT, padx=(0, 8))
        initial_type = self.db.settings.history_type_filter or "ALL"
        self.hist_type_var = tk.StringVar(value=initial_type)
        self.hist_type_cb = ttk.Combobox(
            hist_filter_bar,
            textvariable=self.hist_type_var,
            values=list(HISTORY_TYPE_FILTERS),
            width=16,
            state="readonly",
        )
        self.hist_type_cb.pack(side=tk.LEFT, padx=(0, 12))
        self.hist_type_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_history_filter_changed())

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
        self.hist_columns_menu.add_command(
            label=self._t("devices.reset_column_order"),
            command=self._reset_history_column_order,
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
        self._hist_column_order: list[str] = self._normalize_column_order(
            self.db.settings.history_column_order, HISTORY_TABLE_COLUMNS
        )
        self._suppress_next_hist_sort = False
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

        # Guided Empty State overlay for History table
        self._history_empty_frame = tk.Frame(
            table_frame,
            bg=self._palette["surface"],
            highlightthickness=1,
            highlightbackground=self._palette["border"],
            padx=24,
            pady=18,
        )
        self._history_empty_title_var = tk.StringVar(value="")
        self._history_empty_desc_var = tk.StringVar(value="")
        self._history_empty_title_lbl = tk.Label(
            self._history_empty_frame,
            textvariable=self._history_empty_title_var,
            font=self.font_card_title,
            bg=self._palette["surface"],
            fg=self._palette["fg"],
        )
        self._history_empty_title_lbl.pack(pady=(0, 4))
        self._history_empty_desc_lbl = tk.Label(
            self._history_empty_frame,
            textvariable=self._history_empty_desc_var,
            font=self.font_small,
            bg=self._palette["surface"],
            fg=self._palette["fg_muted"],
            wraplength=360,
            justify=tk.CENTER,
        )
        self._history_empty_desc_lbl.pack(pady=(0, 10))
        self._history_empty_clear_btn = ttk.Button(
            self._history_empty_frame,
            text=self._t("empty.clear_filters"),
            style="Secondary.TButton",
            command=self._clear_all_history_filters,
        )
        self.hist_tree.bind("<Button-3>", self._on_hist_tree_right_click)
        self.hist_tree.bind("<Control-c>", lambda _e: self._copy_selected_history_row())
        self.hist_tree.bind("<Control-C>", lambda _e: self._copy_selected_history_row())
        self._attach_column_drag_reorder(
            self.hist_tree,
            move_callback=self._move_history_column,
            suppress_attr="_suppress_next_hist_sort",
        )

    def _apply_history_responsive_layout(self, compact: bool) -> None:
        if hasattr(self, "hist_search_entry"):
            self.hist_search_entry.configure(width=14 if compact else 24)
        if hasattr(self, "hist_type_cb"):
            self.hist_type_cb.configure(width=13 if compact else 16)


    def _apply_visible_history_columns(self) -> None:
        order = self._normalize_column_order(
            getattr(self, "_hist_column_order", []), HISTORY_TABLE_COLUMNS
        )
        self._hist_column_order = order
        visible = [col for col in order if self._hist_column_vars[col].get()]
        if not visible:
            first_col = order[0]
            self._hist_column_vars[first_col].set(True)
            visible = [first_col]
        self.hist_tree.configure(displaycolumns=visible)


    def _move_history_column(self, src_col: str, dst_col: str) -> None:
        if src_col == dst_col or src_col not in self._hist_column_order or dst_col not in self._hist_column_order:
            return
        self._hist_column_order.remove(src_col)
        dst_idx = self._hist_column_order.index(dst_col)
        self._hist_column_order.insert(dst_idx, src_col)
        self._apply_visible_history_columns()
        self.db.settings.history_column_order = list(self._hist_column_order)
        self.db.save()


    def _reset_history_column_order(self) -> None:
        self._hist_column_order = [col for col, _, _ in HISTORY_TABLE_COLUMNS]
        self._apply_visible_history_columns()
        self.db.settings.history_column_order = []
        self.db.save()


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


    def _copy_selected_history_row(self) -> None:
        self._copy_tree_rows(
            self.hist_tree,
            HISTORY_TABLE_COLUMNS,
            self.hist_tree.selection(),
            include_header=False,
            label_name="history row",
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
        if getattr(self, "_suppress_next_hist_sort", False):
            self._suppress_next_hist_sort = False
            return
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

        if hasattr(self, "hist_clear_search_btn"):
            if self.hist_search_var.get():
                if not self.hist_clear_search_btn.winfo_manager():
                    self.hist_clear_search_btn.pack(side=tk.LEFT, padx=(2, 0))
            else:
                self.hist_clear_search_btn.pack_forget()
        self._update_history_empty_state(len(all_events), len(shown))

    def _clear_all_history_filters(self) -> None:
        self.hist_search_var.set("")
        self.hist_type_var.set("ALL")
        self._on_history_filter_changed()

    def _update_history_empty_state(self, total: int, shown: int) -> None:
        if not hasattr(self, "_history_empty_frame"):
            return
        if shown > 0:
            self._history_empty_frame.place_forget()
            return
        if total == 0:
            self._history_empty_title_var.set(self._t("empty.history_title"))
            self._history_empty_desc_var.set(self._t("empty.history_desc"))
            self._history_empty_clear_btn.pack_forget()
        else:
            self._history_empty_title_var.set(self._t("empty.history_filtered_title"))
            self._history_empty_desc_var.set(
                self._t("empty.history_filtered_desc", total=total)
            )
            if not self._history_empty_clear_btn.winfo_manager():
                self._history_empty_clear_btn.pack()
        self._history_empty_frame.place(relx=0.5, rely=0.52, anchor="center")

    def _refresh_history_empty_theme(self) -> None:
        if not hasattr(self, "_history_empty_frame") or not self._history_empty_frame.winfo_exists():
            return
        pal = self._palette
        self._history_empty_frame.configure(
            bg=pal["surface"],
            highlightbackground=pal["border"],
            highlightcolor=pal["border"],
        )
        self._history_empty_title_lbl.configure(bg=pal["surface"], fg=pal["fg"])
        self._history_empty_desc_lbl.configure(bg=pal["surface"], fg=pal["fg_muted"])


    def _clear_history(self) -> None:
        if not messagebox.askyesno(
            self._t("dlg.clear_hist_title"),
            self._t("dlg.clear_hist_msg"),
            parent=self.root,
        ):
            return
        self.db.clear_history()
        self._refresh_history_table()


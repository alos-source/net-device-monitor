"""Modular view mixins for the Windows 11 Network Device Monitor GUI."""

from .about_view import AboutViewMixin
from .devices_view import DEVICE_TABLE_COLUMNS, DevicesViewMixin
from .history_view import HISTORY_TABLE_COLUMNS, HISTORY_TYPE_FILTERS, HistoryViewMixin
from .settings_view import INTERVAL_OPTIONS, SettingsViewMixin

__all__ = [
    "AboutViewMixin",
    "DEVICE_TABLE_COLUMNS",
    "DevicesViewMixin",
    "HISTORY_TABLE_COLUMNS",
    "HISTORY_TYPE_FILTERS",
    "HistoryViewMixin",
    "INTERVAL_OPTIONS",
    "SettingsViewMixin",
]

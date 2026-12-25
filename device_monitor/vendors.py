"""MAC address prefix (OUI) to manufacturer lookup using an external JSON definition file."""

from __future__ import annotations

import json
from pathlib import Path
import re

from .build_info import get_resource_dir

DEFAULT_VENDORS_PATH = get_resource_dir() / "mac_vendors.json"


class MacVendorDirectory:
    """
    Loads MAC prefix -> Manufacturer mappings from an external JSON file (`mac_vendors.json`)
    and automatically reloads when the file is modified on disk.
    """

    def __init__(self, vendors_path: Path | str = DEFAULT_VENDORS_PATH) -> None:
        self.vendors_path = Path(vendors_path)
        self._mtime: float = -1.0
        self._prefixes: dict[str, str] = {}
        self.reload_if_needed()

    def reload_if_needed(self) -> None:
        """Reload the external vendor file if it has been modified since last load."""
        if not self.vendors_path.exists():
            return
        try:
            current_mtime = self.vendors_path.stat().st_mtime
            if current_mtime == self._mtime:
                return
            raw_data = json.loads(self.vendors_path.read_text(encoding="utf-8-sig"))
            if isinstance(raw_data, dict):
                cleaned_map: dict[str, str] = {}
                for raw_prefix, vendor_name in raw_data.items():
                    vendor_str = str(vendor_name).strip()
                    if not vendor_str:
                        continue
                    prefix_str = str(raw_prefix)
                    if len(prefix_str) == 6 and prefix_str.isalnum():
                        hex_prefix = prefix_str.upper()
                    else:
                        hex_prefix = re.sub(r"[^0-9A-Fa-f]", "", prefix_str).upper()
                    if len(hex_prefix) >= 6:
                        cleaned_map[hex_prefix] = vendor_str
                self._prefixes = cleaned_map
                self._mtime = current_mtime
        except Exception:
            pass

    def lookup(self, mac: str) -> str:
        """
        Look up the manufacturer name for `mac`.
        Checks longest prefix match first (12, 10, 8, 6 hex chars) in `mac_vendors.json`.
        Falls back to 'Private / Randomized MAC' if the IEEE Locally Administered bit is set,
        or 'Unknown' otherwise.
        """
        self.reload_if_needed()
        hex_mac = re.sub(r"[^0-9A-Fa-f]", "", mac.strip()).upper()
        if len(hex_mac) < 6:
            return "Unknown"

        for length in (12, 10, 8, 6):
            if len(hex_mac) >= length:
                candidate = hex_mac[:length]
                if candidate in self._prefixes:
                    return self._prefixes[candidate]

        # Check IEEE 802 Locally Administered Address (LAA) bit (bit 1 of first octet)
        try:
            first_octet = int(hex_mac[:2], 16)
            if (first_octet & 0x02) != 0:
                return "Private / Randomized MAC"
        except ValueError:
            pass

        return "Unknown"


_default_directory = MacVendorDirectory()


def is_randomized_mac(mac: str) -> bool:
    """Return True if `mac` has the IEEE 802 Locally Administered Address (LAA) bit set."""
    hex_mac = re.sub(r"[^0-9A-Fa-f]", "", (mac or "").strip()).upper()
    if len(hex_mac) < 2:
        return False
    try:
        return (int(hex_mac[:2], 16) & 0x02) != 0
    except ValueError:
        return False


def get_manufacturer(mac: str) -> str:
    """Return the manufacturer name for a given MAC address using `mac_vendors.json`."""
    return _default_directory.lookup(mac)


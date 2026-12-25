# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Download and build the compact IEEE OUI MAC vendor lookup database (`mac_vendors.json`).

Fetches the official IEEE Standards Association MA-L (OUI) registry CSV
(`https://standards-oui.ieee.org/oui/oui.csv`), normalizes 6-hex-character
prefixes, applies curated friendly-name overrides (e.g. FRITZ!Box, VirtualBox,
Hyper-V, Synology, Shelly), and writes a compact JSON mapping.

Usage:
    uv run scripts/update_mac_vendors.py
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
from pathlib import Path
import re
import subprocess
from typing import Sequence
import urllib.error
import urllib.request

IEEE_OUI_CSV_URL = "https://standards-oui.ieee.org/oui/oui.csv"
USER_AGENT = "NetworkDeviceMonitor-OUI-Updater/1.0 (+https://github.com/alos-source/net-device-monitor)"

# Curated friendly overrides preserved on top of the raw IEEE registry
CURATED_OVERRIDES: dict[str, str] = {
    "000420": "Slim Devices / Logitech",
    "00089B": "QNAP Systems",
    "000C29": "VMware",
    "001132": "Synology Inc.",
    "00155D": "Microsoft (Hyper-V)",
    "001788": "Philips Lighting (Signify / Hue)",
    "001A22": "eQ-3 (Homematic)",
    "001B63": "Apple Inc.",
    "001DEC": "Marantz / Denon",
    "0024FE": "AVM GmbH (FRITZ!Box)",
    "005056": "VMware",
    "080027": "Oracle VirtualBox",
    "249E7D": "Roborock / Espressif",
    "3CA62F": "AVM GmbH (FRITZ!Box)",
    "444E6D": "AVM GmbH (FRITZ!Box)",
    "529442": "Creality",
    "9CC7A6": "AVM GmbH (FRITZ!Box)",
    "C02506": "AVM GmbH (FRITZ!Box)",
    "CCCE1E": "AVM GmbH (FRITZ!Box)",
    "D0CF13": "Shelly (Allterco / Espressif)",
    "E0286D": "AVM GmbH (FRITZ!Box)",
    "E465B8": "Shelly (Allterco / Espressif)",
    "F0B014": "AVM GmbH (FRITZ!Box)",
}

# Friendly display normalization for common IEEE organization strings
VENDOR_NORMALIZATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^AVM Audiovisuelles Marketing.*$", re.IGNORECASE), "AVM GmbH (FRITZ!Box)"),
    (re.compile(r"^AVM GmbH$", re.IGNORECASE), "AVM GmbH (FRITZ!Box)"),
    (re.compile(r"^Synology Incorporated$", re.IGNORECASE), "Synology Inc."),
    (re.compile(r"^Espressif Inc\.?$", re.IGNORECASE), "Espressif Inc."),
)

LOGGER = logging.getLogger(__name__)


def _clean_vendor_name(raw: str) -> str:
    """Normalize whitespace and apply friendly display names to IEEE vendor strings.

    :param raw: Raw organization name from IEEE CSV.
    :return: Cleaned display name.
    """
    collapsed = " ".join((raw or "").strip().split())
    for pattern, replacement in VENDOR_NORMALIZATIONS:
        if pattern.match(collapsed):
            return replacement
    return collapsed


def download_ieee_oui_csv(url: str = IEEE_OUI_CSV_URL, timeout: int = 30) -> str:
    """Download the IEEE OUI CSV registry over HTTPS (with Windows curl.exe fallback).

    :param url: IEEE OUI CSV URL.
    :param timeout: Socket timeout in seconds.
    :return: Decoded UTF-8 CSV text.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
        return raw_bytes.decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        LOGGER.warning("urllib download failed (%s); trying curl.exe with OS certificate store...", exc)
        result = subprocess.run(
            ["curl.exe", "-fsSL", "-A", USER_AGENT, "--max-time", str(timeout), url],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0 or not result.stdout:
            stderr_msg = result.stderr.decode("utf-8", errors="replace").strip()
            raise OSError(f"curl.exe failed (exit {result.returncode}): {stderr_msg}") from exc
        return result.stdout.decode("utf-8", errors="replace")


def parse_ieee_oui_csv(csv_text: str) -> dict[str, str]:
    """Parse IEEE OUI CSV text into a normalized ``{HEX6: vendor_name}`` dictionary.

    :param csv_text: Raw IEEE OUI CSV content.
    :return: Dictionary mapping 6-character uppercase hex OUIs to vendor names.
    """
    vendors: dict[str, str] = {}
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        assignment = (row.get("Assignment") or "").strip().upper()
        org_name = _clean_vendor_name(row.get("Organization Name") or "")
        if len(assignment) == 6 and all(c in "0123456789ABCDEF" for c in assignment) and org_name:
            vendors[assignment] = org_name
    return vendors


def build_vendor_map(csv_text: str) -> dict[str, str]:
    """Build the final sorted MAC vendor map combining IEEE data with curated overrides.

    :param csv_text: Raw IEEE OUI CSV content.
    :return: Sorted dictionary of normalized hex prefixes to vendor names.
    """
    vendors = parse_ieee_oui_csv(csv_text)
    vendors.update(CURATED_OVERRIDES)
    return dict(sorted(vendors.items()))


def write_vendors_json(output_path: Path, vendors: dict[str, str]) -> None:
    """Write the vendor dictionary to a compact UTF-8 JSON file.

    :param output_path: Destination JSON file path.
    :param vendors: Mapping of hex OUI prefixes to manufacturer names.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(vendors, ensure_ascii=False, separators=(",", ":"))
    output_path.write_text(content, encoding="utf-8")
    LOGGER.info(
        "Wrote %d MAC vendor prefixes to %s (%d KB).",
        len(vendors),
        output_path,
        output_path.stat().st_size // 1024,
    )


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Update mac_vendors.json from the official IEEE OUI registry.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo_root / "mac_vendors.json",
        help="Destination JSON path (default: mac_vendors.json).",
    )
    parser.add_argument(
        "--url",
        default=IEEE_OUI_CSV_URL,
        help="IEEE OUI CSV URL.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional local IEEE oui.csv file instead of downloading.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the MAC vendor database updater CLI.

    :param argv: Optional CLI argument list.
    :return: Exit code (0 on success, 1 on failure).
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = _parse_args(argv)

    if args.input is not None:
        if not args.input.is_file():
            LOGGER.error("Input CSV not found: %s", args.input)
            return 1
        csv_text = args.input.read_text(encoding="utf-8", errors="replace")
    else:
        LOGGER.info("Downloading IEEE OUI registry from %s...", args.url)
        try:
            csv_text = download_ieee_oui_csv(args.url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            LOGGER.error("Failed to download IEEE OUI CSV: %s", exc)
            return 1

    vendors = build_vendor_map(csv_text)
    if len(vendors) < 1000:
        LOGGER.error("Parsed unexpectedly few entries (%d); aborting.", len(vendors))
        return 1

    write_vendors_json(args.output, vendors)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

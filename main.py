"""Entry point for the Network Device Monitor application."""

from __future__ import annotations

import json
import sys

from device_monitor.build_info import get_build_info
from device_monitor.gui import run_app
from device_monitor.vendors import get_manufacturer


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--print-build-info" in args:
        info = get_build_info()
        payload = {
            "version": info.version,
            "build_number": info.build_number,
            "git_commit": info.git_commit,
            "build_timestamp_utc": info.build_timestamp_utc,
            "status_bar_text": info.status_bar_text,
            "vendor_check": get_manufacturer("00:11:32:00:00:01"),
        }
        print(json.dumps(payload, indent=2))
        return 0
    run_app()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

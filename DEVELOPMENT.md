# Development & Build Guide

This document covers running **Network Device Monitor** from source, running the unit test suite, building standalone Windows 11 packages, and cutting releases.

## Architecture Overview

```text
net-device-monitor-repo/
├── main.py                        # Entry point (High-DPI init, --print-build-info, GUI launch)
├── device_monitor/
│   ├── build_info.py              # Build traceability, environment normalization, startup logging
│   ├── database.py                # Thread-safe JSON persistence, change detection, CSV/JSON I/O, profile registry
│   ├── gui.py                     # Application shell, nav rail, scan orchestration, shortcuts, persistence
│   ├── i18n.py                    # Zero-dependency EN/DE catalog & display-time localizers
│   ├── models.py                  # Device, ChangeEvent, AppSettings dataclasses & MAC/URL helpers
│   ├── notifier.py                # Native Windows 11 Toast notifications
│   ├── scanner.py                 # Multi-NIC detection, ping latency, ARP parsing, TCP ports, DHCP, WoL
│   ├── theme.py                   # Win11 Fluent Light/Dark palettes, High-DPI, DWM titlebar, ttk styles
│   ├── vendors.py                 # OUI manufacturer lookup (mac_vendors.json) & LAA randomized-MAC check
│   └── views/
│       ├── devices_view.py        # KPI tiles, device table, inspector form, Web & Port Access
│       ├── history_view.py        # Parameter change history table & filters
│       ├── settings_view.py       # Environment CRUD, cleanup/prune, scan/ports, import/export, global prefs
│       └── about_view.py          # Traceability info, license viewer, manual update check, shortcuts card
├── scripts/
│   └── generate_build_info.py     # Generates _build_info.py, _version_info.txt, and syncs app.manifest
├── tests/
│   ├── test_database.py
│   ├── test_gui.py
│   └── test_scanner_and_models.py
├── build.ps1                      # Local & CI packaging script (Nuitka default, PyInstaller fallback)
├── device_monitor.spec            # PyInstaller --onedir spec (fallback packager)
└── .github/workflows/
    ├── ci.yml                     # Automated Windows unit tests on every push / PR
    └── release.yml                # Automated Windows Nuitka build, smoke test & GitHub Release on v* tags
```

## Running from Source (`uv`)

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/) (zero external runtime dependencies).

Launch the GUI from source:

```powershell
uv run main.py
```

Run the full unit test suite:

```powershell
uv run python -m unittest discover -s tests -v
```

## Building the Standalone Windows 11 Bundle

`build.ps1` generates deterministic build metadata (`device_monitor/_build_info.py`, `device_monitor/_version_info.txt`), syncs `app.manifest`, compiles the portable **Nuitka (`--standalone`)** bundle (`dist\DeviceMonitor\DeviceMonitor.exe`), and packages `dist\v<version>\DeviceMonitor-v<version>-win64-portable.zip` + `.sha256`:

```powershell
.\build.ps1 -Clean
```

Optional flags:
- Preview build actions without modifying files: `.\build.ps1 -Clean -WhatIf`
- Use PyInstaller (`--onedir`) instead of Nuitka: `.\build.ps1 -Clean -Packager PyInstaller`
- Generate metadata only (skip packaging): `.\build.ps1 -SkipPackage`

## Automated CI & Releases

- **CI ([ci.yml](.github/workflows/ci.yml))**: Runs the full `unittest` suite on `windows-latest` on every push to `master`/`main` and every pull request.
- **Release ([release.yml](.github/workflows/release.yml))**: Triggered by pushing a version tag (`git push origin v0.5.3`). Runs all tests, compiles with Nuitka (`--standalone`), smoke-tests the extracted portable ZIP outside the repo (`DeviceMonitor.exe --print-build-info`), and publishes `DeviceMonitor-v<version>-win64-portable.zip` + `.sha256` with auto-generated release notes.

### Cutting a New Release

1. Update `version` in `pyproject.toml` and add release notes to `CHANGELOG.md`.
2. Sync build metadata, `app.manifest`, and `uv.lock`:
   ```powershell
   uv run python scripts/generate_build_info.py
   uv lock --offline
   uv run python -m unittest discover -s tests -v
   ```
3. Commit, create an annotated tag, and push:
   ```powershell
   git add pyproject.toml app.manifest uv.lock CHANGELOG.md
   git commit -m "chore: release vX.Y.Z"
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push origin master vX.Y.Z
   ```

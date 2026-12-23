# Network Device Monitor (Windows 11)

[![CI Tests](https://github.com/alos-source/net-device-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/alos-source/net-device-monitor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A native Windows 11 desktop application built with Python & `uv` to discover, catalog, and monitor network devices by MAC address, track open management ports, detect active DHCP servers, and alert you when device parameters change.

![GUI](./media/GUI.png)

## Features

- **Windows 11 Fluent Desktop UI**:
  - Collapsible left navigation rail with active accent indicator, elevated surface cards, clickable KPI stat tiles (`Online`, `Saved`, `Offline`, `Alerts`, `DHCP Server`), and calm zebra-striped tables.
  - **System / Light / Dark Mode** with automatic Windows 11 theme detection and native dark titlebar.
  - **Multilingual UI (`System` / `English` / `Deutsch`)** with automatic Windows 11 display language detection and instant live switching without restart.
  - **Keyboard Shortcuts**: `F5` (Scan), `Shift+F5` (Rescan selected), `Ctrl+F` (Filter), `Ctrl+N` (New Device), `Ctrl+S` (Save), `Esc` (Cancel scan / clear filter), and `Ctrl+1..4` (Switch views).
  - Per-Monitor V2 High-DPI scaling (`app.manifest` + runtime DPI awareness).
- **Configurable Network Environments (`Home`, `Lab`, `Office`, custom profiles, & `Temporary`)**:
  - Add, rename, or delete custom network environments in **Settings** (persisted in `profile.json` without moving existing database files), or switch live via the `[Home]` badge in the status bar.
  - Each regular environment stores its own device database, change history, subnet, ports, and scan settings under `%LocalAppData%\DeviceMonitor\` (`devices.json`, `devices_<env>.json`, `profile.json`, and rotating `device_monitor.log`), while Theme, Language, and Toast Notifications are shared globally.
  - **Cross-Environment MAC Recognition & Sightings**: Roaming saved devices discovered in another environment (including `Temporary`) automatically carry over their Name, Notes, and `Personal / Mobile` flag, and **Device Details** displays read-only **Seen in:** (`first_seen → last_seen`) timestamps across environments.
  - **`Temporary` mode** runs purely in memory for ad-hoc scans on guest/other networks—always starts empty, clears on close, and never alters your regular environments.
  - Includes a **Smart Subnet Mismatch Guardrail** (warns before mixing a different subnet into a populated environment and offers to switch to `Temporary`), startup hints when connected to another environment's subnet, **Prune Offline Unsaved** (removes stale offline discovered entries / rotated random MACs while keeping saved devices), and **Clear All Devices** in Settings.
- **MAC-Based Device Catalog**:
  - Uniquely identifies devices by normalized MAC address (`AA:BB:CC:DD:EE:FF`) with OUI manufacturer lookup (`mac_vendors.json`), IEEE 802 randomized-MAC detection, custom **Device Name**, fixed **Location** (or **Personal / Mobile** flag), and **Notes**.
  - Supports **CSV & JSON Import / Export** (including German Excel semicolon CSVs with localized headers and environment-scoped default filenames), column visibility toggling (including an optional sortable **Ping** column), sorting, and one-click row/cell copy.
- **Non-Blocking Multi-NIC Network, Port, Latency & DHCP Discovery**:
  - Editable **Subnet** dropdown pre-populated with all detected local IPv4 adapters (physical LANs first) and automatic subnet-to-NIC binding for Wake-on-LAN and DHCP broadcasts.
  - Concurrent ping sweep with automatic **Ping Latency (ms)** measurement, locale-independent Windows ARP lookup, customizable TCP port scan, single-device **Rescan**, **Quick Ping**, right-click **Continuous Ping (`ping -t`)**, and active/rogue **DHCP server detection** with progress bar and **Cancel** support.
  - One-click launch for HTTP, HTTPS, RDP (`mstsc.exe`), and SSH for online devices; **Last seen online** timestamp and **Wake-on-LAN (WoL)** (with automatic notice for randomized MACs) for offline devices.
- **Change Detection & Native Notifications**:
  - Tracks IP changes, open-port changes, online/offline transitions, new devices, and DHCP server changes/conflicts in a filterable **History** view with **Windows 11 Toast Notifications** and optional **Auto-Scan**.

## Privacy & Offline-First

- **100% local & offline-first**: All device databases, history, and logs stay strictly on your PC under `%LocalAppData%\DeviceMonitor\`.
- **Zero telemetry & zero background internet traffic**: No analytics, no cloud accounts, and no automatic update pings (the optional **Check for Updates** button in **About / Info** only queries GitHub Releases when you explicitly click it).
- **No administrator privileges required** and **zero external runtime dependencies** (Python standard library only).

## Running with `uv`

Launch the desktop GUI from source:

```powershell
uv run main.py
```

Run the unit test suite:

```powershell
uv run python -m unittest discover -s tests -v
```

## Building & Releasing the Standalone Windows 11 Executable

Generate deterministic build metadata (`device_monitor/_build_info.py`, `device_monitor/_version_info.txt`) and compile the portable **Nuitka (`--standalone`)** bundle (`dist\DeviceMonitor\DeviceMonitor.exe`) into `dist\v<version>\DeviceMonitor-v<version>-win64-portable.zip` + `.sha256` (pass `-Packager PyInstaller` to use PyInstaller instead):

```powershell
.\build.ps1 -Clean
```

Preview build actions without modifying files:

```powershell
.\build.ps1 -Clean -WhatIf
```

### Automated CI & GitHub Releases

- Pushing to `master` or opening a pull request runs [ci.yml](.github/workflows/ci.yml) on `windows-latest` to execute the full unit test suite automatically.
- Pushing a version tag (e.g. `git push origin v0.5.3`) triggers [release.yml](.github/workflows/release.yml), which runs the full test suite, compiles and smoke-tests the native **Nuitka (`--standalone`)** portable bundle on `windows-latest`, and publishes `DeviceMonitor-v<version>-win64-portable.zip` + `DeviceMonitor-v<version>-win64-portable.zip.sha256` as a GitHub Release with auto-generated release notes.

## License

Licensed under the [MIT License](LICENSE). See [CHANGELOG.md](CHANGELOG.md) for release history.

# Network Device Monitor (Windows 11)

A native Windows 11 desktop application built with Python & `uv` to discover, catalog, and monitor network devices by MAC address, track open management ports, detect active DHCP servers, and alert you when device parameters change.

![GUI](./media/GUI.png)

## Features

- **Windows 11 Fluent Desktop UI**:
  - Collapsible left navigation rail with active accent indicator, elevated surface cards, clickable KPI stat tiles (`Online`, `Saved`, `Offline`, `Alerts`, `DHCP Server`), and calm zebra-striped tables.
  - **System / Light / Dark Mode** with automatic Windows 11 theme detection and native dark titlebar.
  - **Multilingual UI (`System` / `English` / `Deutsch`)** with automatic Windows 11 display language detection and instant live switching without restart.
  - Per-Monitor V2 High-DPI scaling (`app.manifest` + runtime DPI awareness).
- **Isolated Network Environments (`Home`, `Lab`, `Office`, `Temporary`)**:
  - Switch live from **Settings** or by clicking the `[Home]` badge in the status bar.
  - Each regular environment stores its own device database, change history, subnet, ports, filters, and scan settings under `%LocalAppData%\DeviceMonitor\` (`devices.json`, `devices_lab.json`, `devices_office.json`, `profile.json`, and rotating `device_monitor.log`).
  - **`Temporary` mode** runs purely in memory for ad-hoc scans on guest/other networks—always starts empty, clears on close, and never alters your regular environments.
  - Includes a **Smart Subnet Mismatch Guardrail** (warns before mixing a different subnet into a populated environment and offers to switch to `Temporary`), startup hints when connected to another environment's subnet, and a one-click **Cleanup Environment** option in Settings.
- **MAC-Based Device Catalog**:
  - Uniquely identifies devices by normalized MAC address (`AA:BB:CC:DD:EE:FF`) with OUI manufacturer lookup (`mac_vendors.json`), custom **Device Name**, fixed **Location** (or **Personal / Mobile** flag), and **Notes**.
  - Supports **CSV & JSON Import / Export**, column visibility toggling, sorting, and one-click row/cell copy.
- **Non-Blocking Multi-NIC Network, Port & DHCP Discovery**:
  - Editable **Subnet** dropdown pre-populated with all detected local IPv4 adapters (physical LANs first) and automatic subnet-to-NIC binding for Wake-on-LAN and DHCP broadcasts.
  - Concurrent ping sweep, locale-independent Windows ARP lookup, customizable TCP port scan, single-device **Rescan**, and active/rogue **DHCP server detection** with progress bar and **Cancel** support.
  - One-click launch for HTTP, HTTPS, RDP (`mstsc.exe`), and SSH for online devices; **Last seen online** timestamp and **Wake-on-LAN (WoL)** for offline devices.
- **Change Detection & Native Notifications**:
  - Tracks IP changes, open-port changes, online/offline transitions, new devices, and DHCP server changes/conflicts in a filterable **History** view with **Windows 11 Toast Notifications** and optional **Auto-Scan**.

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

Generate deterministic build metadata (`device_monitor/_build_info.py`) and package `dist\DeviceMonitor.exe` plus a versioned release folder `dist\v<version>\` containing `DeviceMonitor-v<version>-win64.exe` and `DeviceMonitor-v<version>-win64.exe.sha256`:

```powershell
.\build.ps1 -Clean
```

Preview build actions without modifying files:

```powershell
.\build.ps1 -Clean -WhatIf
```

### Automated GitHub Releases

Pushing a version tag (e.g. `git push origin v0.4.0`) triggers [release.yml](.github/workflows/release.yml), which runs the full test suite, builds and smoke-tests `DeviceMonitor.exe` on `windows-latest`, and publishes `DeviceMonitor-v<version>-win64.exe` + `DeviceMonitor-v<version>-win64.exe.sha256` as a GitHub Release with auto-generated release notes.

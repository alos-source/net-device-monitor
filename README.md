# Network Device Monitor (Windows 11)

[![CI Tests](https://github.com/alos-source/net-device-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/alos-source/net-device-monitor/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/alos-source/net-device-monitor)](https://github.com/alos-source/net-device-monitor/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A lightweight, **100% local** Windows 11 desktop app to discover, organize, and monitor devices on your local network by MAC address — with open-port detection, ping latency, active DHCP server detection, Wake-on-LAN, and change alerts.

**[⬇️ Download Latest Release for Windows 11 (Portable ZIP)](https://github.com/alos-source/net-device-monitor/releases/latest)**

![GUI](./media/GUI.png)

## Quick Start (No Installation Required)

1. Download **`DeviceMonitor-v*-win64-portable.zip`** from the [Latest Release](https://github.com/alos-source/net-device-monitor/releases/latest).
2. Extract the ZIP to any folder (e.g. `C:\Tools\DeviceMonitor`).
3. Double-click **`DeviceMonitor.exe`** — no installer and no administrator privileges required.

*(Optional: verify the download integrity using the accompanying `.sha256` file.)*

## Key Features

- **Native Windows 11 Look & Feel**
  - **System / Light / Dark Mode** (automatically follows Windows 11, including dark titlebar) and Per-Monitor V2 High-DPI scaling.
  - **English & German UI** (`System` / `English` / `Deutsch`) with instant live language switching.
  - Clickable KPI stat tiles (`Online`, `Saved`, `Offline`, `Alerts`, `DHCP Server`), customizable column visibility, **drag-and-drop column reordering**, and one-click row/cell copy.
- **Flexible Network Environments**
  - Manage separate profiles (**Home**, **Lab**, **Office**, or your own custom names — add, rename, or delete in **Settings**) so work, home, and lab networks never mix.
  - **`Temporary` mode** runs purely in memory for guest or ad-hoc networks — always starts empty and clears automatically on close.
  - **Smart Subnet Mismatch Guardrail** warns before scanning a different subnet into a populated environment, and **Cross-Environment MAC Recognition** automatically identifies your saved roaming devices (showing **Seen in:** timestamps across environments).
- **Network, Port, Ping & DHCP Discovery**
  - Multi-NIC subnet selector pre-populated with all local IPv4 adapters.
  - Fast concurrent scan with **Ping Latency (ms)** measurement, **Quick Ping**, optional sortable **Ping** column, right-click **Continuous Ping (`ping -t`)**, customizable TCP port scanning, single-device **Rescan**, and active/rogue **DHCP server detection**.
  - One-click launch for **HTTP**, **HTTPS**, **RDP**, and **SSH** on online devices; **Last seen online** timestamp and **Wake-on-LAN (WoL)** on offline devices.
- **MAC-Based Catalog & Alerts**
  - Identifies devices by MAC address with automatic manufacturer lookup (OUI) and randomized-MAC detection, custom names, fixed **Location** or **Personal / Mobile** flags, and notes.
  - **Prune Offline Unsaved** cleans up stale offline discovered entries (e.g. rotated random MACs) without touching saved devices.
  - Tracks IP, port, online/offline, and DHCP changes in **History** with optional **Windows 11 Toast Notifications** and **Auto-Scan**.
  - **CSV & JSON Import / Export** (including German Excel semicolon CSVs).

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `F5` | Scan Network |
| `Shift+F5` | Rescan selected device |
| `Ctrl+F` | Focus search / filter box |
| `Ctrl+N` | New device form |
| `Ctrl+S` | Save device details |
| `Ctrl+D` | Toggle Device Details panel |
| `Esc` | Cancel active scan or clear filter |
| `Ctrl+1` … `Ctrl+4` | Switch views (Devices, History, Settings, About) |

## Privacy & Offline-First

- **100% local**: All device lists, settings, history, and logs stay exclusively on your PC under `%LocalAppData%\DeviceMonitor\`.
- **Zero telemetry & zero background internet traffic**: No analytics, no cloud accounts, and no automatic update pings (the optional **Check for Updates** button in **About / Info** only queries GitHub Releases when you explicitly click it).
- **Open Source**: Licensed under the [MIT License](LICENSE).

## Documentation & Development

- Release history: [CHANGELOG.md](CHANGELOG.md)
- Building from source, running unit tests, and CI/CD packaging: [DEVELOPMENT.md](DEVELOPMENT.md)

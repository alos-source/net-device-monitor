# Changelog

All notable changes to **Network Device Monitor** are documented in this file.

## [0.7.0] - 2026-12-25

### Added
- **Full IEEE OUI MAC Vendor Database (~40,788 Prefixes)**: Upgraded `mac_vendors.json` from ~80 curated entries to the full official IEEE OUI registry while preserving friendly overrides (`AVM GmbH (FRITZ!Box)`, `Synology Inc.`, `Oracle VirtualBox`, `Microsoft (Hyper-V)`, `Shelly`, `eQ-3`), plus a reusable PEP 723 updater script (`scripts/update_mac_vendors.py`).
- **Extended LAN Discovery (mDNS, SSDP/UPnP, NetBIOS & HTTP `<title>`)**:
  - Automatically resolves Windows/Samba hostnames via NetBIOS (`UDP 137`), Apple/Linux/AirPrint/Cast devices via mDNS (`UDP 5353`, RFC 6762 QU bit), smart TVs/routers via SSDP/UPnP (`UDP 1900`), and web UI titles on already-open ports.
  - Displays discovered model/title details in **Device Details → Detected Info** (searchable via Filter and used as a display fallback for unnamed devices), with a per-environment **Extended Device Discovery** toggle in **Settings**.
- **Default Gateway MAC Environment Fingerprinting**: Automatically learns each environment's router MAC from local OS ARP/ipconfig (0 packets, no Windows Location permission needed) to distinguish identical subnets (e.g. multiple `192.168.178.0/24` FRITZ!Box networks) and protect against cross-router mismatches.
- **Live Wi-Fi / Adapter Refresh**: Automatically refreshes the `Subnet:` dropdown and `Local IP` when switching networks (on window focus and dropdown open).
- **Smart Mobile Default for Randomized MACs**: Newly discovered unknown devices with IEEE Locally Administered / randomized MACs default to **Personal / Mobile** (manual overrides stay preserved).
- **Automated VirusTotal Upload & Clean-Release CI Guard**: GitHub Release workflow automatically submits the portable ZIP to VirusTotal v3, embeds the SHA-256 and live VirusTotal report link in release notes, enforces `uv sync --locked`, and blocks `-dirty` tag releases.

### Changed
- **Quieter Single-Device Rescan**: Uses local `ipconfig /all` DHCP info instead of broadcasting `DHCPINFORM` to the entire subnet (~0.5 s faster, zero broadcast noise).
- **Live Source Build Metadata**: Source checkouts always resolve live `pyproject.toml` version and Git commit instead of picking up a stale local `_build_info.py`.

## [0.6.0] - 2026-12-24

### Added
- **Clean Portable ZIP Root (Native Win32 Launcher)**: Compiled a tiny statically linked Win32 `DeviceMonitor.exe` launcher (`scripts/launcher.c` / `scripts/launcher.rc`) that lives alongside `README.md` and `LICENSE` in the ZIP root while keeping all Nuitka `.dll`/`.pyd` runtime files neatly tucked inside `app\`.
- **Responsive Small-Window Layout (`820 × 600` & Half-Screen Snap)**:
  - Lowered minimum window size from `1024 × 680` to `820 × 600`.
  - Added a collapsible, vertically scrollable **Device Details** inspector (`Details ▸` / `Ctrl+D`, persisted across sessions, auto-opening on **+ New Device**) that automatically stacks below the device table at full width on narrow windows (`< 980` logical px).
  - Auto-collapses the left navigation rail below `1100` logical px (restoring the user's expanded preference when widened) and adds vertical scrolling + responsive control wrapping across **Settings**, **About**, and **History**.
- **UI/UX Polish**:
  - Theme-aware hover tooltips with keyboard shortcuts on the navigation rail and primary toolbar controls.
  - Guided empty states with one-click **Scan Network** / **Clear Filters** actions in **Devices** and **History**.
  - Inline `✕` clear buttons on search boxes, filtered row counter (`X of Y`) in **Devices**, unsaved-changes highlight (`Save •`) in **Device Details**, and inline `✓` micro-feedback on **Copy** buttons.
- **Documentation & Social Preview Tooling**: Rewrote `README.md` for end-users, moved developer/CI instructions into `DEVELOPMENT.md`, and added a reusable PEP 723 social preview generator (`scripts/generate_social_preview.py`).

## [0.5.3] - 2026-12-23

### Changed
- Switched Windows release compiler from PyInstaller to **Nuitka (`--standalone`)** compiling Python to native C/MSVC machine code (eliminating PyInstaller bootloader false positives while keeping `-Packager PyInstaller` as an optional fallback in `build.ps1`).
- Updated `get_resource_dir()` in `build_info.py` to seamlessly resolve bundled resources in Nuitka standalone, PyInstaller, and source runs.

## [0.5.2] - 2026-12-23

### Changed
- Switched Windows PyInstaller packaging from self-extracting `--onefile` to fast-starting `--onedir` portable ZIP (`DeviceMonitor-v0.5.2-win64-portable.zip`) to improve startup speed and reduce antivirus false positives.

## [0.5.1] - 2026-12-23

### Added
- **MIT License & In-App Legal Links**: Added OSI MIT `LICENSE` file, in-app **View License** dialog, and **Source Code (GitHub)** link in **About / Info**.
- **Manual Check for Updates**: Strictly offline-first **Check for Updates** button in **About / Info** querying GitHub Releases only when clicked.
- **Windows File Properties & Portable ZIP**: Generated PyInstaller `VSVersionInfo` version resource (`Properties → Details`) and added `DeviceMonitor-v<ver>-win64-portable.zip` + `.sha256` to local and GitHub Release builds.
- **Documentation**: Added `CHANGELOG.md`, CI/MIT badges, and a **Privacy & Offline-First** section in `README.md`.

## [0.5.0] - 2026-12-23

### Added
- **Configurable Network Environments**: Add, rename, and delete custom network environments in Settings (`profile.json` registry) without moving existing database files.
- **Cross-Environment MAC Recognition & Sightings**: Saved roaming devices discovered in another environment (including `Temporary`) automatically carry over their Name, Notes, and `Personal / Mobile` flag; **Device Details** displays read-only **Seen in:** (`first_seen → last_seen`) timestamps across environments.
- **Ping Latency & Quick Ping**: Automatic round-trip ping latency (ms) during scans/rescans, color-coded **Ping** display + **Quick Ping** button in Device Details, optional sortable **Ping** table column, and right-click **Continuous Ping (`ping -t`)**.
- **Drag-and-Drop Column Reordering**: Reorder columns directly by dragging headers in both **Devices** and **History** tables (persisted per environment, with **Reset Column Order**).
- **Keyboard Shortcuts**: `F5` (Scan), `Shift+F5` (Rescan), `Ctrl+F` (Filter), `Ctrl+N` (New Device), `Ctrl+S` (Save), `Esc` (Cancel scan / clear filter), `Ctrl+1..4` (Switch views), plus a reference card in **About / Info**.
- **Randomized-MAC Improvements & Prune Offline Unsaved**: Localized manufacturer fallbacks (`Private / Zufällige MAC`, `Unbekannt`), WoL unavailability notice for randomized MACs, and **Prune Offline Unsaved** in Settings.
- **Release & Distribution Polish**: MIT `LICENSE` + in-app license viewer, GitHub repo link, manual **Check for Updates** button, Windows `VSVersionInfo` file properties resource, portable `.zip` release archive, German Excel CSV header support, and automated Windows CI workflow (`ci.yml`).

### Changed
- Reorganized **Settings** into clearly scoped cards (**Active Environment**, **Environment Settings**, **Global App Settings**), moving **Windows 11 Toast Notifications** to Global App Settings.
- Modularized GUI into `device_monitor/theme.py` and `device_monitor/views/` (`devices_view.py`, `history_view.py`, `settings_view.py`, `about_view.py`) and split tests into `test_database.py`, `test_gui.py`, and `test_scanner_and_models.py`.

## [0.4.0] - 2026-12-19

### Added
- **Multilingual UI (`System` / `English` / `Deutsch`)** with Windows 11 display language auto-detection and instant live switching.
- Automatic `app.manifest` version synchronization in `scripts/generate_build_info.py`.

### Fixed
- Eliminated UI flicker during single-device **Rescan** and **Clear Alert**.
- Fixed Windows CI test issues with 8.3 short paths and `GITHUB_RUN_NUMBER`.

## [0.3.0] - 2026-12-18

### Added
- **Temporary** in-memory session mode (#1), **Cleanup Environment** (#3), and **Last seen online** timestamps for offline devices (#4).
- Multi-NIC subnet selector with automatic NIC binding for Wake-on-LAN and DHCP broadcasts.
- **Smart Subnet Mismatch Guardrail** and startup subnet-match hints.

## [0.2.0] - 2026-12-06

### Added
- Windows 11 Fluent UI refresh with **System / Light / Dark Mode**, native dark titlebar, clickable KPI tiles, elevated surface cards, `Location` + `Personal / Mobile` flags, and automated PyInstaller release packaging (`build.ps1` + `release.yml`).

## [0.1.0] - 2026-11-30

### Added
- Initial Windows 11 Network Device Monitor with MAC-based catalog, ARP/ping/port/DHCP discovery, Web/RDP/SSH quick access, Wake-on-LAN, Change History, and Windows 11 Toast notifications.

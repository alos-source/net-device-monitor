# Software Specification

This specification is clustered into two parts:
- **Part I — Generic Standards & Reusable Architecture Patterns**: Project-independent conventions, Windows 11 desktop standards, persistence/state lifecycle, and `uv` toolchain rules reusable across Python applications.
- **Part II — Application-Specific Specification (`device-monitor`)**: Domain models, network/port scanning logic, protocol client launchers, Wake-on-LAN, and change detection specific to the Network Device Monitor.

---

# Part I: Generic Standards & Reusable Architecture Patterns

## 1. Development & Toolchain Standards (`uv`)

- **Package & Environment Manager**: Always use **`uv`** (`pyproject.toml` + `uv.lock`) instead of raw `pip`, `venv`, `poetry`, or `conda`.
- **Standard Commands**:
  - Initialize project: `uv init`
  - Add/remove dependencies: `uv add <pkg>` / `uv remove <pkg>`
  - Run application: `uv run main.py`
  - Run test suite: `uv run python -m unittest discover -s tests -v`
- **Minimal External Dependencies**: Prefer Python standard library modules (`tkinter`, `json`, `csv`, `socket`, `subprocess`, `concurrent.futures`, `ctypes`) where they provide clean, zero-build native functionality on Windows 11.

## 2. Layered Application Architecture

Desktop utilities are structured into decoupled modules so business logic and persistence remain testable without a running GUI:

```mermaid
flowchart TD
    Entry["main.py (CLI / GUI Entry Point)"] --> UI["GUI Layer (gui.py)"]
    UI --> Store["Persistence & State Layer (database.py)"]
    UI --> Services["Background Services / Workers (scanner.py)"]
    UI --> OS["OS Integration Layer (notifier.py)"]
    Store --> Models["Domain & Settings Models (models.py)"]
    Services --> Models
```

- **UI Thread Responsiveness**: Any blocking I/O or external command execution runs in background worker threads (`threading.Thread` / `ThreadPoolExecutor`) and marshals UI updates back to the main thread via `root.after(0, ...)`.
- **Subprocess Execution on Windows**: Background CLI calls (`powershell`, `ping`, `arp`, `ipconfig`) must use `subprocess.CREATE_NO_WINDOW` to prevent flashing console windows and must parse output in a **locale-independent** manner (compatible with both German and English Windows 11 installations).

## 3. Windows 11 Desktop UI & UX Conventions

- **High-DPI Scaling**: Enable Windows Per-Monitor High-DPI awareness (`SetProcessDpiAwareness(2)`) before initializing the `tk.Tk` root window.
- **Native Notifications**: Dispatch non-intrusive system alerts via the Windows 11 WinRT `ToastNotificationManager` API ([notifier.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/notifier.py)), with a toggle to enable/disable notifications and a test button in the toolbar.
- **Responsive Multi-Item Layouts**: Dynamic action panels (such as lists of buttons/actions per item) must adapt to >2 items using multi-column grids and scrollable containers so controls are never clipped.

## 4. Settings & UI State Persistence Lifecycle

- **Atomic JSON Storage**: Application state and settings are written atomically via a temporary file (`.json.tmp` $\rightarrow$ `.json`) anchored to the application directory so working-directory changes never misplace data.
- **Save on Change & Close / Restore on Open**:
  - All user-facing configuration and view states are persisted automatically on change and inside the `WM_DELETE_WINDOW` close handler ([`_on_close`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/gui.py#L1401-L1405)) and restored on startup ([`__init__`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/gui.py#L47-L89)):
    - Window geometry (`width × height + X + Y`) and maximized (`zoomed`) state
    - Active filter checkboxes and search query text
    - Table sort column and sort direction (ascending/descending)
    - Last selected item in the main view
    - Background job toggles and intervals

## 5. Generic Data Import & Export Mechanism

- **Supported Formats**: Both **CSV (`.csv`)** and **JSON (`.json`)** via native Windows file dialogs.
- **Excel & Locale Compatibility**:
  - CSV exports use `utf-8-sig` (UTF-8 with BOM) so German/international characters (`ä, ö, ü`) open cleanly in Microsoft Excel.
  - CSV imports auto-detect both comma (`,`) and semicolon (`;`) delimiters and support files with or without a header row.
- **Non-Destructive Merge**: Importing basic master data adds new records and updates editable metadata on existing records without wiping runtime state.

---

# Part II: Application-Specific Specification (`device-monitor`)

## 6. Domain Purpose & Scope

**Network Device Monitor** maintains a database of local network devices keyed by **MAC address** and **Device Name**, discovers their current **IPv4 address** and **open TCP management ports**, provides one-click access to their management interfaces (**HTTP**, **HTTPS**, **RDP**, **SSH**) and **Wake-on-LAN (WoL)**, and alerts the user whenever device parameters change.

### Module Mapping

| File | Application-Specific Role |
| :--- | :--- |
| [main.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/main.py) | Launches `DeviceMonitorApp`. |
| [device_monitor/models.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py) | [`Device`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py#L69-L128), [`ChangeEvent`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py#L131-L156), [`AppSettings`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py#L159-L207), [`normalize_mac`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py#L33-L38), and [`port_to_url`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/models.py#L60-L69). |
| [device_monitor/database.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/database.py) | [`DeviceDatabase`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/database.py#L18-L515) managing `devices.json`, scan diffing ([`apply_scan_results`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/database.py#L327-L470)), and device CSV/JSON import/export. |
| [device_monitor/scanner.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/scanner.py) | Subnet detection, ping sweep, `arp -a` parser, port scanner ([`scan_network`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/scanner.py#L157-L308)), and WoL broadcaster ([`send_wol_magic_packet`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/scanner.py#L322-L361)). |
| [device_monitor/vendors.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/vendors.py) | [`MacVendorDirectory`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/vendors.py#L12-L70) & [`get_manufacturer`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/vendors.py#L76-L78) resolving MAC prefixes from the external [mac_vendors.json](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/mac_vendors.json) file with automatic hot-reload on file change. |
| [device_monitor/gui.py](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/gui.py) | [`DeviceMonitorApp`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/gui.py#L53-L1415) split-pane device table, inspector, port launcher, WoL buttons, and change history log. |

---

## 7. Application Data Schemas

### 7.1 `Device` Schema
Keyed by normalized uppercase MAC address (`AA:BB:CC:DD:EE:FF`):

| Field | Type | Description |
| :--- | :--- | :--- |
| `mac` | `str` | Unique hardware identifier (`AA:BB:CC:DD:EE:FF`). Accepts `AA-BB-...`, `AA:BB:...`, or `AABB.CCDD.EEFF` on input. |
| `name` | `str` | User-assigned Device Name (e.g., `"Synology NAS"`). |
| `saved` | `bool` | `true` if saved in the device database; `false` if newly discovered and unnamed. |
| `ip` | `str` | Current or last known IPv4 address. |
| `hostname` | `str` | Reverse-DNS hostname resolved during network scan. |
| `open_ports` | `list[int]` | Open TCP ports detected in the last scan. |
| `online` | `bool` | Reachability status in the latest scan. |
| `first_seen` / `last_seen` | `str` | Timestamps (`YYYY-MM-DD HH:MM:SS`) of first discovery and last online contact. |
| `last_changed` | `str` | Timestamp of the most recent parameter change. |
| `has_unacknowledged_change` | `bool` | Highlights the row in amber (`⚠`) until cleared by the user. |
| `last_change_summary` | `str` | Summary of the latest change (e.g., `"IP: 192.168.1.10 -> 192.168.1.24"`). |
| `notes` | `str` | Optional user notes. |

**Basic Export/Import Subset**: `mac`, `name`, `ip`, `notes`, `saved`.

### 7.2 `ChangeEvent` Schema
| Field | Type | Description |
| :--- | :--- | :--- |
| `timestamp` | `str` | Event timestamp (`YYYY-MM-DD HH:MM:SS`). |
| `mac` / `device_name` | `str` | Target device MAC and display name. |
| `change_type` | `str` | `NEW_DEVICE`, `IP_CHANGED`, `PORTS_CHANGED`, `STATUS_CHANGED`, `DEVICE_ADDED`, `DEVICE_RENAMED`, `DEVICE_REMOVED`. |
| `old_value` / `new_value` | `str` | Previous and new parameter values. |
| `description` | `str` | Human-readable event description. |

---

## 8. Domain Workflows & Features

### 8.1 Network Discovery & Port Scanning
1. **Subnet Detection**: Auto-detects the local IPv4 `/24` subnet (editable in the toolbar).
2. **Ping Sweep**: Pings all hosts in the subnet (`ping -n 1 -w 300 <ip>`) concurrently so active devices populate the Windows ARP table and powered-off devices are invalidated.
3. **ARP Resolution**: Parses `arp -a` via regex `(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})`, ignoring broadcast/multicast addresses (`FF:FF:FF:FF:FF:FF`, `01:00:5E:...`, `33:33:...`, `224.0.0.0/4`, `.255`), and includes the local PC's own MAC/IP.
4. **Port & Hostname Scan**: Probes configured TCP ports (`80, 443, 8080, 8443, 5000, 5001, 8000, 8888, 9000, 3000, 22, 3389` by default) and resolves reverse-DNS hostnames.

### 8.2 Protocol-Aware Management Client Dispatch
Each open port is mapped to its management protocol and launched with the corresponding native client ([`_open_port_action`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/gui.py#L839-L872)):

| Port(s) | URI Format | Icon | Launch Action |
| :--- | :--- | :--- | :--- |
| `80`, `3000`, `5000`, `8000`, `8080`, `8888`, `9000` | `http://<ip>[:<port>]` | 🌐 | Opens in default web browser (`webbrowser.open`). |
| `443`, `5001`, `8443`, `9443` | `https://<ip>[:<port>]` | 🔒 | Opens in default web browser (`webbrowser.open`). |
| `3389` | `rdp://<ip>` | 🖥 | Launches Windows Remote Desktop client (`mstsc.exe /v:<ip>`). |
| `22` | `ssh://<ip>` | 💻 | Opens an interactive SSH terminal window (`cmd.exe /c start "SSH <ip>" ssh <ip>`). |

### 8.3 Wake-on-LAN (WoL) for Offline Saved Devices
- Enabled whenever a saved device is offline (`dev.saved and not dev.online`) via the Inspector card, the Web-Management panel, or the row context menu.
- Sends a 102-byte WoL magic packet (`6 × 0xFF` + `16 × MAC`) bound to the local LAN interface to both the subnet broadcast address (e.g., `192.168.x.255`) and `255.255.255.255` on UDP ports `9` and `7`.

### 8.4 Parameter Change Detection & Alerts
- Compares every scan against stored state to detect:
  - **IP address changes** (`IP_CHANGED`)
  - **Opened or closed TCP ports** (`PORTS_CHANGED`)
  - **Online / Offline transitions** (`STATUS_CHANGED`)
  - **Newly discovered MAC addresses** (`NEW_DEVICE`)
- Highlights affected rows (`⚠`), logs events in the bottom **Parameter Change History** table, and sends a **Windows 11 Toast Notification**.

### 8.5 MAC Prefix / Manufacturer Lookup (`mac_vendors.json`)
- Resolves each device's hardware manufacturer from the external [mac_vendors.json](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/mac_vendors.json) file (`{"AA:BB:CC": "Manufacturer Name", ...}`).
- Supports 3-byte OUI prefixes (`AA:BB:CC`) as well as longer 4-, 5-, or 6-byte overrides (longest prefix wins) and automatically hot-reloads whenever `mac_vendors.json` is edited on disk.
- If a MAC prefix is not listed in `mac_vendors.json`, checks the IEEE 802 Locally Administered Address (LAA) bit (`first_octet & 0x02 != 0`) to distinguish `"Private / Randomized MAC"` from `"Unknown"`.
- Displays the resolved manufacturer in both the **Device Table (`Manufacturer` column)** (sortable and searchable) and the **Device Database Entry** inspector panel.

### 8.6 Active DHCP Server Detection & Conflict Alerting
- Combines two complementary discovery mechanisms ([`detect_dhcp_servers`](file:///c:/Users/alexa/SynologyDrive/Dokumente/Projekte/Skripte/device-monitor/device_monitor/scanner.py#L279-L296)):
  1. **OS Lease Inspection (`ipconfig /all`)**: Extracts the `DHCP-Server` / `DHCP Server` IPv4 address from active network adapters (supporting both German and English Windows 11 locales).
  2. **Active RFC 2131 `DHCPINFORM` Broadcast Probe**: Broadcasts a stateless `DHCPINFORM` (Option 53 = 8) UDP packet to `:67` and parses `DHCPOFFER` / `DHCPACK` replies (Option 54 Server Identifier) to detect additional or rogue DHCP servers on the LAN.
- Displays `👑 DHCP` in the device table's **Status** column, in the **Summary Bar** (`👑 DHCP: <ip>`), and in the **Device Database Entry** inspector (`👑 Active DHCP Server`), and allows filtering by typing `dhcp` in the search box.
- Logs `DHCP_CHANGED` events when a device's DHCP server status changes and raises a `DHCP_CONFLICT` warning alert if more than one active DHCP server is detected on the same subnet.

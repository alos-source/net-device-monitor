# Network Device Monitor (Windows 11)

A native Windows 11 desktop GUI application managed with **`uv`** to discover, catalog, and monitor network devices by MAC address and Device Name, inspect open web-management ports, and alert you when device parameters change.

## Features

- **MAC-Based Device Database (`devices.json`)**:
  - Every device is uniquely identified by its normalized MAC address (`AA:BB:CC:DD:EE:FF`) and a custom **Device Name**.
  - Supports both **auto-discovery** (scan your subnet and save/name found devices) and **manual entry** (`+ New Device`).
- **Network & Port Discovery**:
  - Automatically detects your active local IPv4 `/24` subnet (editable in the toolbar).
  - Performs a fast concurrent ping sweep + Windows ARP table lookup (`arp -a`, compatible with German & English Windows 11 locales).
  - Scans customizable web & management TCP ports (`80, 443, 8080, 8443, 5000, 5001, 8000, 8888, 9000, 3000, 22, 3389` by default).
- **One-Click Web-Management Access**:
  - Displays clickable `http://` and `https://` buttons in the right-hand inspector for every open port on the selected device.
  - **Double-click** any row in the device table to open its primary web-management URL directly in your default browser.
- **Parameter Change Detection & Notifications**:
  - Automatically detects and logs changes to:
    - **IP Address** (`IP_CHANGED`)
    - **Open TCP Ports** (`PORTS_CHANGED`)
    - **Online / Offline Status** (`STATUS_CHANGED`)
    - **Newly Discovered Devices** (`NEW_DEVICE`)
  - Highlights changed devices in the table (`⚠`) until acknowledged, records a full timestamped **Parameter Change History Log**, and sends native **Windows 11 Toast Notifications**.
  - Optional background **Auto-Scan** timer (`1 min` to `30 min`).

## Running with `uv`

Launch the desktop GUI:

```powershell
uv run main.py
```

Run the test suite:

```powershell
uv run python -m unittest discover -s tests -v
```


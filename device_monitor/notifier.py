"""Windows 11 Toast Notification sender using native WinRT APIs via PowerShell."""

from __future__ import annotations

import html
import subprocess
import sys
import threading

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

# Windows built-in PowerShell AppUserModelId so toast notifications work out of the box
# on Windows 10/11 without requiring a custom Start Menu shortcut registration.
POWERSHELL_AUMID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"


def send_windows_toast(title: str, message: str, async_send: bool = True) -> None:
    """Send a native Windows 11 Toast Notification."""
    if sys.platform != "win32":
        return

    if async_send:
        threading.Thread(
            target=_send_toast_sync,
            args=(title, message),
            daemon=True,
        ).start()
    else:
        _send_toast_sync(title, message)


def _send_toast_sync(title: str, message: str) -> None:
    safe_title = html.escape(title, quote=True).replace("'", "&#39;")
    safe_message = html.escape(message, quote=True).replace("'", "&#39;")

    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] > $null; "
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
        "ContentType = WindowsRuntime] > $null; "
        f"$xmlStr = '<toast><visual><binding template=\"ToastGeneric\">"
        f"<text>{safe_title}</text>"
        f"<text>{safe_message}</text>"
        f"</binding></visual></toast>'; "
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
        "$xml.LoadXml($xmlStr); "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{POWERSHELL_AUMID}').Show($toast);"
    )

    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=8,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        # Never crash the application if toast notification fails
        pass


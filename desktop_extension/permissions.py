# desktop_extension/permissions.py
import subprocess
import platform
from PyQt6.QtWidgets import QMessageBox, QPushButton


def _open_settings(url):
    subprocess.run(['open', url], check=False)


def _check_accessibility():
    """Returns True if Accessibility permission is granted."""
    try:
        from ctypes import cdll, c_bool
        fw = cdll.LoadLibrary(
            '/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices'
        )
        fw.AXIsProcessTrusted.restype = c_bool
        return bool(fw.AXIsProcessTrusted())
    except Exception:
        return True   # can't determine — assume ok


def _check_chrome_automation():
    """Returns True if Terminal is allowed to control Chrome via AppleScript."""
    try:
        r = subprocess.run(
            ['osascript', '-e', 'tell application "Google Chrome" to get name'],
            capture_output=True, timeout=3
        )
        return r.returncode == 0
    except Exception:
        return True


def _check_chrome_js():
    """Returns True if Chrome allows JavaScript from Apple Events."""
    try:
        r = subprocess.run(
            ['osascript', '-e',
             'tell application "Google Chrome"\n'
             '    execute active tab of front window javascript "1+1"\n'
             'end tell'],
            capture_output=True, text=True, timeout=4
        )
        return 'turned off' not in r.stderr and r.returncode == 0
    except Exception:
        return True


def _dialog(title, message, settings_url):
    box = QMessageBox()
    box.setWindowTitle(title)
    box.setText(message)
    box.setIcon(QMessageBox.Icon.Warning)

    open_btn = box.addButton("Open Settings", QMessageBox.ButtonRole.ActionRole)
    box.addButton("Later", QMessageBox.ButtonRole.RejectRole)

    box.exec()
    if box.clickedButton() == open_btn:
        _open_settings(settings_url)


def request_permissions():
    """Check and prompt for required macOS permissions. Call once on startup."""
    if platform.system() != 'Darwin':
        return

    if not _check_accessibility():
        _dialog(
            "Accessibility Permission Required",
            "VoiceForm needs Accessibility access so it can type into fields on screen.\n\n"
            "1. Click 'Open Settings'\n"
            "2. Go to Privacy & Security → Accessibility\n"
            "3. Enable your Terminal (or Python) in the list\n"
            "4. Relaunch the floater",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
        )

    if not _check_chrome_automation():
        _dialog(
            "Chrome Automation Permission Required",
            "VoiceForm needs Automation access to read and fill Google Forms in Chrome.\n\n"
            "1. Click 'Open Settings'\n"
            "2. Go to Privacy & Security → Automation\n"
            "3. Enable Terminal → Google Chrome\n"
            "4. Relaunch the floater",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation"
        )

    if not _check_chrome_js():
        _dialog(
            "Enable JavaScript from Apple Events in Chrome",
            "VoiceForm needs Chrome to allow JavaScript from Apple Events "
            "to fill Google Form fields.\n\n"
            "In Chrome menu bar:\n"
            "View → Developer → Allow JavaScript from Apple Events ✓\n\n"
            "Then tap the mic again.",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation"
        )

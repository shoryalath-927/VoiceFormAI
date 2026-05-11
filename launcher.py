# launcher.py — in FORMS/ root folder
# Run this: python launcher.py

import sys, os, threading, subprocess, webbrowser, time
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon, QPixmap, QColor


def start_django():
    """Start your existing Django server"""
    os.chdir(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'speech')
    )
    subprocess.Popen(
        [sys.executable, 'manage.py', 'runserver', '--noreload'],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )


class Tray(QSystemTrayIcon):
    def __init__(self):
        px = QPixmap(32, 32)
        px.fill(QColor('#1D9E75'))
        super().__init__(QIcon(px))
        self.setToolTip("VoiceForm AI")
        self.floater = None
        menu = QMenu()
        menu.addAction(
            "📄 Open Web App",
            lambda: webbrowser.open("http://127.0.0.1:8000")
        )
        menu.addAction(
            "🪟 Launch Floater",
            self._show_floater
        )
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.setContextMenu(menu)
        self.show()

    def _show_floater(self):
        if self.floater and self.floater.isVisible():
            self.floater.hide()
            return
        from desktop_extension.floating_widget import FloatingWidget
        self.floater = FloatingWidget()
        self.floater.show()


if __name__ == '__main__':
    # Ensure project root is on path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    # Load API keys so the desktop extension can reach OpenAI
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'speech', '.env'))

    # Start Django in background
    threading.Thread(target=start_django, daemon=True).start()
    time.sleep(2)  # wait for Django to boot

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    tray = Tray()
    print("✅ VoiceForm AI running — right-click the tray icon")
    sys.exit(app.exec())

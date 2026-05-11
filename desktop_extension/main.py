# desktop_extension/main.py
import sys
from PyQt6.QtWidgets import QApplication
from desktop_extension.floating_widget import FloatingWidget

if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    w = FloatingWidget()
    w.show()
    sys.exit(app.exec())

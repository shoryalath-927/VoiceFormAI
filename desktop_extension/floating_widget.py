# desktop_extension/floating_widget.py
import platform
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QLabel, QComboBox,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPoint
from PyQt6.QtGui import QGuiApplication


def _set_accessory_mode():
    if platform.system() != 'Darwin':
        return
    try:
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:
        pass


def _ask_permissions():
    if platform.system() != 'Darwin':
        return
    try:
        from desktop_extension.permissions import request_permissions
        request_permissions()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Background workers
# ---------------------------------------------------------------------------

class AutoFillWorker(QThread):
    status = pyqtSignal(str)
    done   = pyqtSignal(object)   # dict payload

    def __init__(self, profile_id: int):
        super().__init__()
        self.profile_id = profile_id

    def run(self):
        from desktop_extension.screen_detector import get_fields_from_screen
        from desktop_extension.field_filler import auto_fill_profile_fields
        try:
            self.status.emit("Scanning form fields...")
            screen_mode, fields = get_fields_from_screen()

            if not fields:
                self.done.emit({
                    'filled': 0, 'total': 0, 'unfilled': [],
                    'mode': screen_mode, 'profile_name': '',
                    'error': "No form fields detected on screen.",
                })
                return

            self.status.emit(f"Matching {len(fields)} fields to profile...")
            filled_map, unfilled, profile_name = auto_fill_profile_fields(
                self.profile_id, fields, screen_mode
            )
            self.done.emit({
                'filled':       len(filled_map),
                'total':        len(fields),
                'unfilled':     unfilled,
                'mode':         screen_mode,
                'profile_name': profile_name,
                'error':        None,
            })
        except Exception as e:
            self.done.emit({
                'filled': 0, 'total': 0, 'unfilled': [],
                'mode': 'unknown', 'profile_name': '', 'error': str(e),
            })


class VoiceWorker(QThread):
    status = pyqtSignal(str)
    mode   = pyqtSignal(str)
    done   = pyqtSignal(bool, str)

    def __init__(self, target_field: str = "", screen_mode: str = ""):
        super().__init__()
        self.target_field = target_field
        self.screen_mode  = screen_mode

    def run(self):
        import subprocess
        from desktop_extension.screen_detector import get_fields_from_screen
        from desktop_extension.voice_engine import listen_until_silence
        from desktop_extension.field_filler import fill_via_django

        try:
            prev_app = None
            if platform.system() == 'Darwin':
                try:
                    r = subprocess.run(
                        ['osascript', '-e',
                         'tell application "System Events" to name of '
                         'first application process whose frontmost is true'],
                        capture_output=True, text=True, timeout=2,
                    )
                    prev_app = r.stdout.strip()
                except Exception:
                    pass

            if self.target_field:
                # Guided mode: we know which field to fill
                screen_mode = self.screen_mode or "browser"
                fields = [{'label': self.target_field, 'type': screen_mode}]
                self.mode.emit(f"📝 {self.target_field}")
                self.status.emit("🎙 Speak the value now...")
            else:
                # Free mode: detect from screen
                self.status.emit("Scanning screen...")
                screen_mode, fields = get_fields_from_screen()
                _LABELS = {
                    'google_form':   '📋 Google Form',
                    'google_sheets': '📊 Google Sheets',
                    'direct_type':   '📝 Text editor',
                    'messaging':     '💬 Messaging app',
                    'browser':       '🌐 Browser form',
                    'excel':         '📊 Excel',
                    'desktop_app':   '🖥️ Desktop app',
                    'unknown':       '⌨️ Any input field',
                }
                self.mode.emit(_LABELS.get(screen_mode, '⌨️'))
                self.status.emit("🎙 Speak now...")

            transcript = listen_until_silence()
            if not transcript:
                self.done.emit(False, "Nothing heard. Try again.")
                return

            self.status.emit("Processing...")
            result = fill_via_django(transcript, fields, screen_mode, prev_app=prev_app)

            if result:
                self.done.emit(True, f"✓ {result['field']} → {result['value']}")
            else:
                self.done.emit(False, "Could not match field.")

        except Exception as e:
            self.done.emit(False, f"Error: {e}")


# ---------------------------------------------------------------------------
# Floating UI
# ---------------------------------------------------------------------------

class FloatingWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._drag            = QPoint()
        self._worker          = None
        self._auto_worker     = None
        self._profiles        = []
        self._unfilled_fields = []   # labels still needing voice input
        self._current_mode    = ""   # screen_mode set by auto-fill

        _set_accessory_mode()
        _ask_permissions()
        self._init_window()
        self._init_ui()

    def _init_window(self):
        self.setFixedSize(240, 320)
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.FramelessWindowHint  |
            Qt.WindowType.WindowDoesNotAcceptFocus   # never steal focus from the browser
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # show without activating
        screen = QGuiApplication.primaryScreen().geometry()
        self.move(screen.width() - 260, screen.height() - 360)

    def _init_ui(self):
        self.setStyleSheet("""
            QWidget   { background: rgba(10,10,10,240); border-radius: 18px; }
            QLabel    { color: #aaa; font-size: 11px; }
            QComboBox {
                background: #1a1a1a; color: #ddd;
                border: 1px solid #333; border-radius: 8px;
                padding: 5px 10px; font-size: 11px;
            }
            QComboBox::drop-down  { border: none; width: 20px; }
            QComboBox QAbstractItemView {
                background: #1a1a1a; color: #ddd; border: 1px solid #333;
                selection-background-color: #1D9E75;
            }
            QPushButton#autofill {
                background: #1a1a2e; color: #1D9E75;
                border: 1px solid #1D9E75; border-radius: 8px;
                font-size: 11px; padding: 6px;
            }
            QPushButton#autofill:hover    { background: #1D9E75; color: white; }
            QPushButton#autofill:disabled { color: #444; border-color: #333; }
            QPushButton#close {
                background: transparent; color: #444; border: none; font-size: 13px;
            }
            QPushButton#close:hover { color: #e24b4a; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(6)

        # Close
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setFixedHeight(22)
        close.clicked.connect(self.hide)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

        # Profile picker
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("— select profile —", userData=None)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        layout.addWidget(self.profile_combo)

        # Auto-fill button
        self.autofill_btn = QPushButton("🔄  Auto-fill from Profile")
        self.autofill_btn.setObjectName("autofill")
        self.autofill_btn.setFixedHeight(32)
        self.autofill_btn.setEnabled(False)
        self.autofill_btn.clicked.connect(self._start_autofill)
        layout.addWidget(self.autofill_btn)

        # Mode / next-field hint
        self.mode_lbl = QLabel("Select a profile above")
        self.mode_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.mode_lbl)

        # Mic
        self.mic = QPushButton("🎤")
        self.mic.setFixedSize(64, 64)
        self.mic.setStyleSheet(self._btn_style("#1D9E75"))
        self.mic.clicked.connect(self._start_voice)
        layout.addWidget(self.mic, alignment=Qt.AlignmentFlag.AlignCenter)

        # Status
        self.status_lbl = QLabel("Tap mic then speak")
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_lbl.setWordWrap(True)
        layout.addWidget(self.status_lbl)

        # Result
        self.result_lbl = QLabel("")
        self.result_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_lbl.setStyleSheet("color: #1D9E75; font-weight: bold;")
        self.result_lbl.setWordWrap(True)
        layout.addWidget(self.result_lbl)

    # ------------------------------------------------------------------
    # Profile loading
    # ------------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._load_profiles()

    def _load_profiles(self):
        from desktop_extension.field_filler import fetch_profiles
        self._profiles = fetch_profiles()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem("— select profile —", userData=None)
        for p in self._profiles:
            name = p.get('full_name') or p.get('relation') or ''
            label = f"{p['profile_name']}  ({name})" if name else p['profile_name']
            self.profile_combo.addItem(label, userData=p['id'])
        self.profile_combo.blockSignals(False)

    def _on_profile_changed(self, idx):
        pid = self.profile_combo.itemData(idx)
        self.autofill_btn.setEnabled(pid is not None)
        self._unfilled_fields.clear()
        self.result_lbl.setText("")
        if pid is not None:
            self.mode_lbl.setText("Profile ready — tap Auto-fill")
            self.status_lbl.setText("Or tap mic to speak freely")
        else:
            self.mode_lbl.setText("Select a profile above")
            self.status_lbl.setText("Tap mic then speak")

    def _selected_pid(self):
        return self.profile_combo.itemData(self.profile_combo.currentIndex())

    # ------------------------------------------------------------------
    # Auto-fill flow
    # ------------------------------------------------------------------

    def _start_autofill(self):
        pid = self._selected_pid()
        if pid is None or (self._auto_worker and self._auto_worker.isRunning()):
            return

        self._unfilled_fields.clear()
        self.result_lbl.setText("")
        self.autofill_btn.setEnabled(False)

        self._auto_worker = AutoFillWorker(pid)
        self._auto_worker.status.connect(self.status_lbl.setText)
        self._auto_worker.done.connect(self._on_autofill_done)
        self._auto_worker.start()

    def _on_autofill_done(self, info: dict):
        self.autofill_btn.setEnabled(self._selected_pid() is not None)

        if info.get('error'):
            self.status_lbl.setText(info['error'])
            return

        self._current_mode    = info.get('mode', '')
        self._unfilled_fields = list(info.get('unfilled', []))
        filled = info.get('filled', 0)
        total  = info.get('total', 0)

        if total == 0:
            self.status_lbl.setText("No fields detected on screen.")
            return

        self.result_lbl.setText(f"✓ Filled {filled}/{total} from profile")

        remaining = len(self._unfilled_fields)
        if remaining == 0:
            self.mode_lbl.setText("✅ All fields filled!")
            self.status_lbl.setText("Form complete.")
        else:
            nxt = self._unfilled_fields[0]
            self.mode_lbl.setText(f"{remaining} field(s) need voice")
            self.status_lbl.setText(f"Tap mic → speak for: {nxt}")

    # ------------------------------------------------------------------
    # Voice fill flow
    # ------------------------------------------------------------------

    def _start_voice(self):
        if self._worker and self._worker.isRunning():
            return
        self.result_lbl.setText("")
        self.mic.setStyleSheet(self._btn_style("#e24b4a"))

        target = self._unfilled_fields[0] if self._unfilled_fields else ""
        self._worker = VoiceWorker(target_field=target, screen_mode=self._current_mode)
        self._worker.status.connect(self.status_lbl.setText)
        self._worker.mode.connect(self.mode_lbl.setText)
        self._worker.done.connect(self._on_voice_done)
        self._worker.start()

    def _on_voice_done(self, success: bool, msg: str):
        self.mic.setStyleSheet(self._btn_style("#1D9E75"))
        if success:
            self.result_lbl.setText(msg)
            if self._unfilled_fields:
                self._unfilled_fields.pop(0)
            remaining = len(self._unfilled_fields)
            if remaining == 0:
                self.mode_lbl.setText("✅ All fields filled!")
                self.status_lbl.setText("Form complete.")
            else:
                nxt = self._unfilled_fields[0]
                self.mode_lbl.setText(f"{remaining} field(s) remaining")
                self.status_lbl.setText(f"Tap mic → speak for: {nxt}")
        else:
            self.status_lbl.setText(msg)
            if self._unfilled_fields:
                self.mode_lbl.setText(f"Retry: {self._unfilled_fields[0]}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _btn_style(self, color):
        return (
            f"QPushButton {{ background: {color}; border-radius: 32px; "
            f"font-size: 26px; border: none; color: white; "
            f"font-family: 'Apple Color Emoji', 'Segoe UI Emoji', sans-serif; }}"
        )

    def mousePressEvent(self, e):
        self._drag = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e):
        if not self._drag.isNull():
            self.move(self.pos() + e.globalPosition().toPoint() - self._drag)
            self._drag = e.globalPosition().toPoint()

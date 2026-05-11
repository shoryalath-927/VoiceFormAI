# desktop_extension/screen_detector.py
import json
import platform
import subprocess

SYSTEM = platform.system()   # 'Darwin' | 'Windows' | 'Linux'

MESSAGING_APPS = [
    'whatsapp', 'telegram', 'slack', 'discord',
    'messages', 'signal', 'microsoft teams', 'zoom',
]

TEXT_EDITORS = [
    'notes', 'textedit', 'word', 'pages', 'notion',
    'obsidian', 'bear', 'ulysses', 'ia writer', 'scrivener',
    'sublime text', 'visual studio code', 'atom', 'typora',
]

if SYSTEM == 'Windows':
    try:
        import win32gui, win32process, psutil, pywinauto
        _WIN = True
    except ImportError:
        _WIN = False
else:
    _WIN = False


def detect_active_screen():
    """Returns: 'google_form' | 'google_sheets' | 'browser' | 'excel' | 'desktop_app' | 'unknown'"""
    if SYSTEM == 'Darwin':
        return _detect_macos()
    if SYSTEM == 'Windows' and _WIN:
        return _detect_windows()
    return 'unknown'


def get_fields_from_screen():
    """Returns (mode, fields_list).  fields_list = [{'label': str, 'type': str}, ...]"""
    mode = detect_active_screen()
    fields = []

    if SYSTEM == 'Darwin':
        if mode == 'google_form':
            fields = _get_google_form_fields()
        elif mode == 'browser':
            fields = _get_browser_form_fields() or _get_ui_fields_macos()
        elif mode in ('google_sheets', 'messaging', 'direct_type'):
            fields = []
        else:
            fields = _get_ui_fields_macos()
    elif SYSTEM == 'Windows' and _WIN:
        if mode == 'excel':
            fields = _get_excel_fields()
        else:
            fields = _get_ui_fields_windows()

    return mode, fields


# ── macOS ─────────────────────────────────────────────────────────────────────

def _detect_macos():
    # Get frontmost app name
    app_script = '''\
tell application "System Events"
    name of first application process whose frontmost is true
end tell'''
    try:
        r = subprocess.run(['osascript', '-e', app_script],
                           capture_output=True, text=True, timeout=3)
        app = r.stdout.strip().lower()
    except Exception:
        return 'unknown'

    if any(m in app for m in MESSAGING_APPS):
        return 'messaging'

    if any(t in app for t in TEXT_EDITORS):
        return 'direct_type'

    browsers = ['chrome', 'firefox', 'safari', 'edge', 'brave', 'arc']
    if not any(b in app for b in browsers):
        if 'excel' in app or 'numbers' in app:
            return 'excel'
        return 'desktop_app'

    # It's a browser — check the active tab URL
    if 'chrome' in app or 'brave' in app or 'edge' in app:
        url_script = '''\
tell application "Google Chrome"
    URL of active tab of front window
end tell'''
    elif 'firefox' in app:
        return 'browser'
    elif 'arc' in app:
        url_script = '''\
tell application "Arc"
    URL of active tab of front window
end tell'''
    else:  # safari
        url_script = '''\
tell application "Safari"
    URL of current tab of front window
end tell'''

    try:
        r = subprocess.run(['osascript', '-e', url_script],
                           capture_output=True, text=True, timeout=3)
        url = r.stdout.strip().lower()
        if 'docs.google.com/forms' in url:
            return 'google_form'
        if 'docs.google.com/spreadsheets' in url:
            return 'google_sheets'
    except Exception:
        pass

    return 'browser'


def _run_chrome_js(js):
    """Execute JS in Chrome's active tab via AppleScript. Returns stdout string."""
    script = f'tell application "Google Chrome"\nset r to execute active tab of front window javascript "{js}"\nend tell\nr'
    r = subprocess.run(['osascript', '-e', script],
                       capture_output=True, text=True, timeout=5)
    return r.stdout.strip()


def _get_google_form_fields():
    # All JS uses single quotes to avoid AppleScript escaping issues
    js = (
        "(function(){"
        "var fields=[];"
        "var els=document.querySelectorAll("
        "'.freebirdFormviewerComponentsQuestionBaseTitle,.M7eMe');"
        "if(els.length===0){"
        "els=document.querySelectorAll('[role=heading]');}"
        "els.forEach(function(el){"
        "var t=el.innerText.trim().replace(' *','').trim();"
        "if(t&&t.length>0&&t.length<100)fields.push(t);});"
        "var u=fields.filter(function(v,i,a){return a.indexOf(v)===i;});"
        "return JSON.stringify(u);"
        "})()"
    )
    try:
        raw = _run_chrome_js(js)
        # AppleScript sometimes wraps the result in extra quotes
        raw = raw.strip().strip('"').replace('\\"', '"')
        field_list = json.loads(raw)
        print(f"Google Form fields: {field_list}")
        return [{'label': f, 'type': 'google_form'} for f in field_list]
    except Exception as e:
        print(f"Google Form field read error: {e}")
        return []


def _get_browser_form_fields():
    """Extract form fields from a generic browser page via Chrome JS injection."""
    js = (
        "(function(){"
        "var fields=[];"
        "var seen=new WeakSet();"
        # Strategy 1: inputs associated with <label> elements
        "document.querySelectorAll('label').forEach(function(lbl){"
        "var text=lbl.innerText.replace(/[*:]/g,'').trim();"
        "if(!text||text.length>80)return;"
        "var inp=lbl.control||(lbl.htmlFor?document.getElementById(lbl.htmlFor):null);"
        "if(inp&&!seen.has(inp)&&(inp.tagName==='INPUT'||inp.tagName==='TEXTAREA'||inp.tagName==='SELECT')){"
        "seen.add(inp);"
        "fields.push({label:text,type:inp.type||inp.tagName.toLowerCase()});}"
        "});"
        # Strategy 2: inputs with placeholder / name / aria-label
        "document.querySelectorAll("
        "'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]),"
        "textarea,select').forEach(function(inp){"
        "if(seen.has(inp))return;"
        "var t=inp.getAttribute('aria-label')||inp.placeholder||inp.name||inp.id||'';"
        "t=t.replace(/[_\\-]/g,' ').trim();"
        "if(t&&t.length<80){seen.add(inp);fields.push({label:t,type:inp.type||inp.tagName.toLowerCase()});}"
        "});"
        "return JSON.stringify(fields);"
        "})()"
    )
    try:
        raw = _run_chrome_js(js)
        raw = raw.strip().strip('"').replace('\\"', '"')
        field_list = json.loads(raw)
        print(f"Browser form fields: {[f['label'] for f in field_list]}")
        return [{'label': f['label'], 'type': 'browser'} for f in field_list if f.get('label')]
    except Exception as e:
        print(f"Browser form field read error: {e}")
        return []


def _get_ui_fields_macos():
    script = '''\
tell application "System Events"
    try
        set proc to first application process whose frontmost is true
        set el to (first UI element of proc whose focused is true)
        try
            set lbl to description of el
            if lbl is not "" then return lbl
        end try
        try
            return title of el
        end try
        return "Input field"
    on error
        return "Input field"
    end try
end tell'''
    try:
        r = subprocess.run(['osascript', '-e', script],
                           capture_output=True, text=True, timeout=3)
        label = r.stdout.strip() or 'Input field'
        return [{'label': label, 'type': 'macos'}]
    except Exception:
        return [{'label': 'Input field', 'type': 'macos'}]


# ── Windows ───────────────────────────────────────────────────────────────────

def _detect_windows():
    try:
        hwnd = win32gui.GetForegroundWindow()
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        name = psutil.Process(pid).name().lower()
        if any(b in name for b in ['chrome', 'firefox', 'edge', 'brave']):
            return 'browser'
        if 'excel' in name:
            return 'excel'
        return 'desktop_app'
    except Exception:
        return 'unknown'


def _get_ui_fields_windows():
    fields = []
    try:
        app = pywinauto.Application(backend='uia').connect(
            handle=win32gui.GetForegroundWindow()
        )
        window = app.top_window()
        for i, edit in enumerate(window.descendants(control_type='Edit')):
            try:
                name = edit.element_info.name or f'Field {i+1}'
                fields.append({'label': name, 'control': edit, 'type': 'uia'})
            except Exception:
                continue
    except Exception as e:
        print(f"UI field detection error: {e}")
    return fields


def _get_excel_fields():
    try:
        import win32com.client
        xl = win32com.client.GetActiveObject("Excel.Application")
        ws = xl.ActiveSheet
        cell = xl.ActiveCell
        header = ws.Cells(1, cell.Column).Value
        return [{'label': header or f'Column {cell.Column}', 'type': 'excel', 'cell': cell}]
    except Exception as e:
        print(f"Excel detection error: {e}")
        return []

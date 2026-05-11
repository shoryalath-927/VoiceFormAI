# desktop_extension/field_filler.py
import platform
import subprocess
import requests
import pyautogui
import pyperclip
import time

DJANGO_MATCH_URL  = "http://127.0.0.1:8000/api/fill/desktop-match/"
PROFILES_URL      = "http://127.0.0.1:8000/api/fill/profiles/"
AUTO_FILL_URL     = "http://127.0.0.1:8000/api/fill/auto-fill/"
IS_MAC = platform.system() == 'Darwin'


def fetch_profiles():
    """Return list of profile dicts from Django: [{id, profile_name, relation, full_name}]."""
    try:
        res = requests.get(PROFILES_URL, timeout=5)
        return res.json().get("profiles", [])
    except Exception as e:
        print(f"Profile fetch error: {e}")
        return []


def auto_fill_profile_fields(profile_id: int, fields: list, mode: str):
    """
    Ask Django to match form fields to the profile, then bulk-fill all matched ones.
    Returns (filled_map, unfilled_labels, profile_name).
    - filled_map:      {field_label: value} for every field successfully filled
    - unfilled_labels: list of field labels that had no profile match
    - profile_name:    display name of the profile used
    """
    field_dicts = [{"label": f.get("label", "")} for f in fields if f.get("label")]
    try:
        res = requests.post(AUTO_FILL_URL, json={
            "profile_id": profile_id,
            "fields":     field_dicts,
        }, timeout=10)
        data         = res.json()
        filled       = data.get("filled", {})       # {label: value}
        profile_name = data.get("profile_name", "")
    except Exception as e:
        print(f"Auto-fill API error: {e}")
        all_labels = [f["label"] for f in field_dicts]
        return {}, all_labels, ""

    if filled:
        if mode == "google_form":
            _js_bulk_fill_google_form(filled)
        elif mode == "browser":
            _js_bulk_fill_browser(filled)

    all_labels   = [f["label"] for f in field_dicts]
    unfilled     = [lbl for lbl in all_labels if lbl not in filled]
    return filled, unfilled, profile_name


def _js_bulk_fill_google_form(filled_map: dict):
    """Fill every matched Google Form field in one JS injection — no click needed."""
    import json as _json
    lc_map = {k.lower(): v for k, v in filled_map.items()}
    js = f"""
(function() {{
    var fills = {_json.dumps(lc_map)};
    var filled = [];

    var titleEls = document.querySelectorAll(
        '.freebirdFormviewerComponentsQuestionBaseTitle, .M7eMe, [role=heading]'
    );

    for (var i = 0; i < titleEls.length; i++) {{
        var title = titleEls[i].innerText.replace(' *', '').trim().toLowerCase();
        var val = null;
        for (var key in fills) {{
            if (title.indexOf(key) !== -1 || key.indexOf(title) !== -1) {{
                val = fills[key]; break;
            }}
        }}
        if (val === null) continue;

        var node = titleEls[i].parentElement;
        for (var depth = 0; depth < 8; depth++) {{
            if (!node) break;
            var inp = node.querySelector(
                'input[type=text], input[type=email], input[type=tel],' +
                'input[type=number], input[type=url], textarea'
            );
            if (inp) {{
                var proto = inp.tagName === 'TEXTAREA'
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(inp, val);
                inp.dispatchEvent(new Event('input',  {{bubbles: true}}));
                inp.dispatchEvent(new Event('change', {{bubbles: true}}));
                inp.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
                inp.style.outline = '2px solid #1D9E75';
                (function(el) {{ setTimeout(function() {{ el.style.outline=''; }}, 2000); }})(inp);
                filled.push(title);
                break;
            }}
            node = node.parentElement;
        }}
    }}
    return JSON.stringify(filled);
}})();
"""
    result = _run_js_in_chrome(js)
    print(f"Bulk Google Form fill: {result}")


def _js_bulk_fill_browser(filled_map: dict):
    """Inject JS that fills every matched input on a generic browser page."""
    import json as _json
    lc_map = {k.lower(): v for k, v in filled_map.items()}
    js = f"""
(function() {{
    var fills = {_json.dumps(lc_map)};
    var filled = [];
    var seen = new WeakSet();

    function matchKey(text) {{
        text = (text || '').toLowerCase().replace(/[*:\\-_]/g, ' ').trim();
        for (var key in fills) {{
            if (text.indexOf(key) !== -1 || key.indexOf(text) !== -1) return key;
        }}
        return null;
    }}

    function fillEl(inp, val) {{
        if (seen.has(inp)) return false;
        seen.add(inp);
        var proto = inp.tagName === 'TEXTAREA'
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, 'value').set.call(inp, val);
        inp.dispatchEvent(new Event('input',  {{bubbles: true}}));
        inp.dispatchEvent(new Event('change', {{bubbles: true}}));
        inp.style.outline = '2px solid #1D9E75';
        (function(el) {{ setTimeout(function() {{ el.style.outline=''; }}, 2000); }})(inp);
        return true;
    }}

    // By <label> text
    document.querySelectorAll('label').forEach(function(lbl) {{
        var key = matchKey(lbl.innerText);
        if (!key) return;
        var inp = lbl.control || (lbl.htmlFor ? document.getElementById(lbl.htmlFor) : null);
        if (inp && fillEl(inp, fills[key])) filled.push(key);
    }});

    // By placeholder / aria-label / name / id
    document.querySelectorAll(
        'input:not([type=hidden]):not([type=submit]):not([type=button]), textarea'
    ).forEach(function(inp) {{
        if (seen.has(inp)) return;
        var hint = inp.getAttribute('aria-label') || inp.placeholder || inp.name || inp.id || '';
        var key = matchKey(hint);
        if (key && fillEl(inp, fills[key])) filled.push(key);
    }});

    return JSON.stringify(filled);
}})();
"""
    result = _run_js_in_chrome(js)
    print(f"Bulk browser fill: {result}")


def _js_fill_browser_field(field_label: str, value: str):
    """Fill a single field on a generic browser page via JS — no app switch needed."""
    import json
    lbl_json = json.dumps(field_label.lower())
    val_json = json.dumps(value)

    js = f"""
(function() {{
    var lbl = {lbl_json};
    var val = {val_json};

    function match(text) {{
        text = (text || '').toLowerCase().replace(/[*:\\-_]/g, ' ').trim();
        return text.indexOf(lbl) !== -1 || lbl.indexOf(text) !== -1;
    }}

    function fillEl(inp) {{
        var proto = inp.tagName === 'TEXTAREA'
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, 'value').set.call(inp, val);
        inp.dispatchEvent(new Event('input',  {{ bubbles: true }}));
        inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
        inp.focus();
        inp.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
        inp.style.outline = '2px solid #1D9E75';
        setTimeout(function() {{ inp.style.outline = ''; }}, 1500);
    }}

    // Strategy 1: by <label> text
    var lblEls = document.querySelectorAll('label');
    for (var i = 0; i < lblEls.length; i++) {{
        if (!match(lblEls[i].innerText)) continue;
        var inp = lblEls[i].control ||
                  (lblEls[i].htmlFor ? document.getElementById(lblEls[i].htmlFor) : null);
        if (inp && (inp.tagName === 'INPUT' || inp.tagName === 'TEXTAREA')) {{
            fillEl(inp);
            return 'filled:' + lblEls[i].innerText.trim();
        }}
    }}

    // Strategy 2: by placeholder / aria-label / name / id
    var inputs = document.querySelectorAll(
        'input:not([type=hidden]):not([type=submit]):not([type=button]), textarea'
    );
    for (var j = 0; j < inputs.length; j++) {{
        var hint = inputs[j].getAttribute('aria-label') ||
                   inputs[j].placeholder || inputs[j].name || inputs[j].id || '';
        if (match(hint)) {{
            fillEl(inputs[j]);
            return 'filled:' + hint;
        }}
    }}

    return 'not_found';
}})();
"""
    result = _run_js_in_chrome(js)
    print(f"JS browser fill: {result}")


def fill_via_django(transcript, fields, mode, prev_app=None):
    # Text editors (Notes, Word, etc.) — paste raw transcript, no GPT at all
    if mode == 'direct_type':
        _fill_screen(transcript, prev_app)
        return {"field": "Text area", "value": transcript}

    # Messaging apps — paste raw transcript, GPT only for punctuation cleanup
    if mode == 'messaging':
        cleaned = _format_message(transcript)
        _fill_screen(cleaned, prev_app)
        return {"field": "Message", "value": cleaned}

    if mode == 'excel':
        return _handle_excel(transcript, fields)

    field_labels = [f.get('label', '') for f in fields if f.get('label')]

    try:
        res = requests.post(DJANGO_MATCH_URL, json={
            "transcript": transcript,
            "fields":     field_labels,
            "mode":       mode,
        }, timeout=10)
        data        = res.json()
        value       = data.get('value')
        field_label = data.get('field_label', '')

        if not value:
            return None

        if mode == 'google_form':
            _js_fill_google_form(field_label, value)
        elif mode == 'browser':
            _js_fill_browser_field(field_label, value)
        else:
            # desktop_app / direct_type / messaging / excel — need actual app focus
            _fill_screen(value, prev_app)

        return {"field": field_label or "Field", "value": value}

    except Exception as e:
        print(f"Fill error: {e}")
        return None


def _handle_excel(transcript, fields):
    try:
        res = requests.post(DJANGO_MATCH_URL, json={
            "transcript": transcript,
            "fields":     [f.get('label', '') for f in fields if f.get('label')],
            "mode":       "excel",
        }, timeout=10)
        data  = res.json()
        value = data.get('value')
        if not value:
            return None
        _fill_excel(value)
        return {"field": data.get('field_label', 'Cell'), "value": value}
    except Exception as e:
        print(f"Excel fill error: {e}")
        return None


def _run_js_in_chrome(js_code: str, timeout: int = 8) -> str:
    """
    Write JS to a temp file and run it in Chrome via AppleScript.
    Avoids all quoting/escaping issues with complex JS or special characters in values.
    """
    import tempfile, os
    with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
        f.write(js_code)
        js_path = f.name

    script = f'''set jsCode to read POSIX file "{js_path}"
tell application "Google Chrome"
    set r to execute active tab of front window javascript jsCode
end tell
r'''
    try:
        r = subprocess.run(['osascript', '-e', script],
                           capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            print(f"Chrome JS stderr: {r.stderr.strip()}")
        return r.stdout.strip()
    except Exception as e:
        print(f"Chrome JS error: {e}")
        return ''
    finally:
        try:
            os.unlink(js_path)
        except OSError:
            pass


def _js_fill_google_form(field_label, value):
    """
    Fill a single Google Form field without requiring the user to click anything.
    Starts from title elements (same selectors used by detection, so they always work),
    then walks up the DOM to find the nearest input and fills it via React-compatible setter.
    """
    import json
    lbl_json = json.dumps(field_label.lower())
    val_json = json.dumps(value)

    js = f"""
(function() {{
    var lbl = {lbl_json};
    var val = {val_json};

    // Same selectors as _get_google_form_fields — proven to find titles correctly.
    var titleEls = document.querySelectorAll(
        '.freebirdFormviewerComponentsQuestionBaseTitle, .M7eMe, [role=heading]'
    );

    for (var i = 0; i < titleEls.length; i++) {{
        var title = titleEls[i].innerText.replace(' *', '').trim().toLowerCase();
        if (title.indexOf(lbl) === -1 && lbl.indexOf(title) === -1) continue;

        // Walk UP from the title to find the ancestor that contains the input.
        var node = titleEls[i].parentElement;
        for (var depth = 0; depth < 8; depth++) {{
            if (!node) break;
            var inp = node.querySelector(
                'input[type=text], input[type=email], input[type=tel],' +
                'input[type=number], input[type=url], textarea'
            );
            if (inp) {{
                var proto = inp.tagName === 'TEXTAREA'
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(inp, val);
                inp.dispatchEvent(new Event('input',  {{ bubbles: true }}));
                inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
                inp.focus();
                inp.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
                inp.style.outline = '2px solid #1D9E75';
                setTimeout(function() {{ inp.style.outline = ''; }}, 1500);
                return 'filled:' + title;
            }}
            node = node.parentElement;
        }}
    }}

    return 'not_found';
}})();
"""

    result = _run_js_in_chrome(js)
    print(f"JS fill: {result}")


def _fill_screen(value, prev_app=None):
    """Re-activate the previous app and paste into the focused field."""
    if IS_MAC and prev_app:
        _activate_app(prev_app)
        time.sleep(0.8)
    else:
        time.sleep(1.2)
    _paste(value)


def _activate_app(app_name):
    script = f'tell application "{app_name}" to activate'
    subprocess.run(['osascript', '-e', script], capture_output=True, timeout=3)


def _fill_excel(value):
    try:
        import win32com.client
        xl = win32com.client.GetActiveObject("Excel.Application")
        xl.ActiveCell.Value = value
        pyautogui.press('tab')
    except Exception:
        _fill_screen(value)


def _paste(value):
    """Paste from clipboard into the currently focused field."""
    pst = ('command', 'v') if IS_MAC else ('ctrl', 'v')
    pyperclip.copy(str(value))
    time.sleep(0.05)
    pyautogui.hotkey(*pst)


def _format_message(raw: str) -> str:
    """Add punctuation, spacing, and capitalization to raw Whisper output for messaging."""
    import os, openai
    try:
        client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=300,
            messages=[{"role": "user", "content": (
                f'Fix punctuation and spacing in this Hinglish chat message.\n'
                f'Hinglish = Hindi words written in Roman script mixed with English.\n'
                f'Raw: "{raw}"\n\n'
                'Rules:\n'
                '- Add space after . ? ! ,\n'
                '- Capitalize after a full stop\n'
                '- Fix contractions (its → it\'s, dont → don\'t)\n'
                '- Keep ALL Hindi Roman words exactly as-is '
                  '(yaar, bhai, haan, nahi, theek, kya, aap, main, chal, kal, etc.)\n'
                '- Do NOT translate Hindi words to English\n'
                '- Do NOT change any words — only fix spacing and punctuation\n'
                '- Return ONLY the fixed message, nothing else'
            )}]
        )
        cleaned = res.choices[0].message.content.strip()
        print(f"Raw:     {raw}")
        print(f"Cleaned: {cleaned}")
        return cleaned
    except Exception as e:
        print(f"Format error: {e}")
        return raw   # fall back to raw transcript if GPT fails


def _js_str(s):
    """Escape a string for embedding in a JS single-quoted string literal."""
    return (str(s)
            .replace('\\', '\\\\')
            .replace("'",  "\\'")
            .replace('\n', '\\n')
            .replace('\r', ''))

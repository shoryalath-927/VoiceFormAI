import base64
import json
import os
import re
import openai
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import UserProfile, FilledForm, FormSession

PROFILE_FIELDS = [
    'full_name', 'date_of_birth', 'gender', 'blood_group', 'nationality',
    'phone', 'email', 'address', 'emergency_contact', 'emergency_phone',
    'highest_degree', 'specialization', 'institution', 'year_of_graduation',
    'percentage_cgpa', 'registration_number', 'registration_council',
    'registration_date', 'registration_expiry', 'languages_known',
    'years_of_experience', 'current_designation', 'department',
]


def home(request):
    return render(request, 'fill/home.html')

def forms(request):
    return render(request, 'fill/forms.html')

def fill(request):
    return render(request, 'fill/fill.html')

def review(request):
    return render(request, 'fill/review.html')


def details(request):
    profiles = UserProfile.objects.all().order_by('-updated_at')
    return render(request, 'fill/details.html', {'profiles': profiles})


def profile_view(request, pk):
    profile = get_object_or_404(UserProfile, pk=pk)
    return render(request, 'fill/profile_view.html', {'profile': profile})


def profile_new(request):
    if request.method == 'POST':
        profile = UserProfile()
        profile.profile_name = request.POST.get('profile_name', 'New Profile').strip()
        profile.relation = request.POST.get('relation', 'other').strip()
        for f in PROFILE_FIELDS:
            setattr(profile, f, request.POST.get(f, '').strip())
        profile.save()
        return redirect('details')
    return render(request, 'fill/profile_form.html', {
        'profile': None,
        'relation_choices': UserProfile.RELATION_CHOICES,
    })


def profile_edit(request, pk):
    profile = get_object_or_404(UserProfile, pk=pk)
    if request.method == 'POST':
        profile.profile_name = request.POST.get('profile_name', profile.profile_name).strip()
        profile.relation = request.POST.get('relation', profile.relation).strip()
        for f in PROFILE_FIELDS:
            setattr(profile, f, request.POST.get(f, '').strip())
        profile.save()
        return redirect('details')
    return render(request, 'fill/profile_form.html', {
        'profile': profile,
        'relation_choices': UserProfile.RELATION_CHOICES,
    })


@require_POST
def profile_delete(request, pk):
    profile = get_object_or_404(UserProfile, pk=pk)
    profile.delete()
    return redirect('details')


_oa_client = None

def _openai():
    global _oa_client
    if _oa_client is None:
        _oa_client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
    return _oa_client


SYSTEM_PROMPT = """\
You are a form-filling assistant. The user is speaking to fill in a form field.

Field name: {field_name}
Field type: {field_type}

Extract the value they intend for this field from their speech, then confirm it.

Respond ONLY with a JSON object — no extra text, no markdown fences:
{{"value": "<extracted value or null>", "reply": "<short friendly confirmation, max 15 words>", "done": true or false}}

Rules:
- done=true only when you have a clear, complete value.
- done=false if the speech is ambiguous or incomplete; set value to null and ask a short clarifying question in reply.
- Format values: dates as DD/MM/YYYY, emails lowercase, phone numbers as digits only, percentages as a plain number (e.g. 87.5).
"""


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw.strip())


@csrf_exempt
@require_POST
def transcribe(request):
    audio = request.FILES.get("audio")
    if not audio:
        return JsonResponse({"error": "No audio file provided"}, status=400)
    result = _openai().audio.transcriptions.create(
        model="whisper-1",
        file=(audio.name, audio.read(), audio.content_type),
    )
    return JsonResponse({"transcript": result.text})


@csrf_exempt
@require_POST
def scan_form(request):
    image = request.FILES.get("form")
    if not image:
        return JsonResponse({"error": "No file provided"}, status=400)
    if not image.content_type.startswith("image/"):
        return JsonResponse({"error": "Only image files are supported (JPG, PNG, WebP)"}, status=400)

    image_data = base64.standard_b64encode(image.read()).decode("utf-8")

    response = _openai().chat.completions.create(
        model="gpt-4o",
        max_tokens=2048,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{image.content_type};base64,{image_data}"},
                },
                {
                    "type": "text",
                    "text": (
                        "This is a blank form image. Identify every fillable field.\n\n"
                        "For each field return the bounding box of the WRITING AREA ONLY — "
                        "the blank region where a person would actually write their answer. "
                        "Do NOT include the field label text in the bounding box.\n\n"
                        "Example: if a field looks like\n"
                        "  ┌─────────────────┐\n"
                        "  │ Name:           │  ← label (EXCLUDE — do not include in y)\n"
                        "  │                 │  ← writing area (INCLUDE — y starts here)\n"
                        "  └─────────────────┘\n"
                        "then x,y must be the top-left of the BLANK WRITING AREA, not the 'Name:' label.\n\n"
                        "Coordinate rules (all values are fractions of the full image, 0.0–1.0):\n"
                        "  x, y = top-left corner of the WRITING AREA (below the label text)\n"
                        "  w, h = width and height of the writing area only\n"
                        "  y is measured from the very TOP of the image (including title/header)\n"
                        "  Typical h for a writing area inside a box = 0.03 to 0.06\n"
                        "  Typical h for an underline input line = 0.02 to 0.04\n\n"
                        "CRITICAL: y must point to where the user writes, not to the field label. "
                        "For each row of fields, every field in that row must share the same y value.\n\n"
                        "For a two-column form, return ALL fields left-to-right, top-to-bottom:\n"
                        "  row 1 col A, row 1 col B, row 2 col A, row 2 col B, ...\n\n"
                        "Return ONLY a JSON array, no markdown:\n"
                        '[{"name":"snake_id","label":"Label As Shown",'
                        '"type":"text|date|email|phone|number|textarea",'
                        '"x":0.03,"y":0.18,"w":0.44,"h":0.05},...]\n\n'
                        "Types: date, email, phone, number, textarea, or text."
                    ),
                },
            ],
        }],
    )

    raw = response.choices[0].message.content
    try:
        fields = _extract_json(raw)
        if not isinstance(fields, list):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Could not extract fields from image"}, status=500)

    title = image.name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").title()
    return JsonResponse({"fields": fields, "title": title})


@csrf_exempt
@require_POST
def parse_speech(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    transcript = data.get("transcript", "").strip()
    field_name = data.get("field", "").strip()
    field_type = data.get("field_type", "text").strip()
    history    = data.get("history", [])
    fields     = data.get("fields", [])   # desktop: list of field labels on screen
    mode       = data.get("mode",   "web") # desktop: 'browser' | 'excel' | 'desktop_app'

    if not transcript:
        return JsonResponse({"error": "No transcript provided"}, status=400)
    if not field_name:
        return JsonResponse({"error": "No field specified"}, status=400)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.format(field_name=field_name, field_type=field_type)},
        *history,
        {"role": "user", "content": transcript},
    ]

    response = _openai().chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=200,
        messages=messages,
    )

    raw = response.choices[0].message.content

    try:
        result = _extract_json(raw)
    except (json.JSONDecodeError, ValueError):
        result = {"value": transcript, "reply": "Got it.", "done": True}

    return JsonResponse(result)


@csrf_exempt
@require_POST
def process_speech(request):
    """Legacy endpoint — kept for backwards compatibility."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    transcript = data.get("transcript", "").strip()
    field_name = data.get("field", "")
    history = data.get("history", [])

    if not transcript:
        return JsonResponse({"error": "No transcript provided"}, status=400)

    messages = [
        {
            "role": "system",
            "content": (
                f'You are a helpful assistant filling out a form field called "{field_name}". '
                "Extract the relevant value from the user's speech and confirm it naturally. "
                'Reply in this exact JSON format: {"value": "<extracted value>", "reply": "<friendly confirmation>", "done": true/false}. '
                'Set done=true only when you have a clear complete value.'
            ),
        },
        *history,
        {"role": "user", "content": transcript},
    ]

    response = _openai().chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=256,
        messages=messages,
    )

    raw = response.choices[0].message.content.strip()

    try:
        result = _extract_json(raw)
    except (json.JSONDecodeError, ValueError):
        result = {"value": transcript, "reply": raw, "done": True}

    return JsonResponse(result)


# ── Profile & form-save APIs ──────────────────────────────────────────────────

def _profile_to_dict(profile):
    """Return non-empty profile fields keyed by human-readable label."""
    raw = {
        "Full Name":              profile.full_name,
        "Date of Birth":          profile.date_of_birth,
        "Gender":                 profile.gender,
        "Blood Group":            profile.blood_group,
        "Nationality":            profile.nationality,
        "Phone Number":           profile.phone,
        "Email Address":          profile.email,
        "Address":                profile.address,
        "Emergency Contact Name": profile.emergency_contact,
        "Emergency Contact Phone":profile.emergency_phone,
        "Highest Degree":         profile.highest_degree,
        "Specialization":         profile.specialization,
        "Institution":            profile.institution,
        "Year of Graduation":     profile.year_of_graduation,
        "Percentage / CGPA":      profile.percentage_cgpa,
        "Registration Number":    profile.registration_number,
        "Registration Council":   profile.registration_council,
        "Registration Date":      profile.registration_date,
        "Registration Expiry":    profile.registration_expiry,
        "Languages Known":        profile.languages_known,
        "Years of Experience":    profile.years_of_experience,
        "Current Designation":    profile.current_designation,
        "Department":             profile.department,
    }
    return {k: v for k, v in raw.items() if v}


@csrf_exempt
@require_POST
def generate_form_html(request):
    """Ask GPT to produce a self-contained HTML/CSS replica of the uploaded form,
    with every fillable field marked by a <span data-name="..."> element."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    image_data = data.get('image_data', '')
    fields     = data.get('fields', [])

    if not image_data:
        return JsonResponse({"error": "No image data provided"}, status=400)

    field_list = '\n'.join(
        f'  name="{f.get("name","")}", label="{f.get("label","")}", type="{f.get("type","text")}"'
        for f in fields
    )

    response = _openai().chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=6000,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": image_data}},
                {"type": "text", "text": (
                    "You are given an image of a blank paper form.\n"
                    "Reproduce it as HTML + CSS that looks IDENTICAL to the original.\n\n"
                    "Fillable fields in this form:\n"
                    f"{field_list}\n\n"
                    "Return ONLY a JSON object with exactly two keys — no markdown, no extra text:\n"
                    '{"html": "...", "css": "..."}\n\n'

                    "=== HTML rules ===\n"
                    "1. Reproduce EVERY visual element: labels, headers, borders, boxes, lines, logos, sections.\n"
                    "2. Body width 794px (A4 at 96 dpi), white background.\n"
                    "3. Use semantic class names for styling — NO inline style attributes.\n"
                    "4. For EACH fillable field insert exactly this element at the position the input line/box appears:\n"
                    '   <span class="vf-field" data-name="FIELD_NAME">&nbsp;</span>\n'
                    "   FIELD_NAME must match the name value from the field list above exactly.\n"
                    "5. Use <table> layouts where the original has grid/tabular structure.\n"
                    "6. No <style> block inside HTML — all CSS goes in the css key.\n"
                    "7. No JavaScript, no external resources, no base64 images.\n"
                    "8. Return only the content inside <body> (no <html>/<head> wrapper).\n\n"

                    "=== CSS rules ===\n"
                    "1. Target every element used in the HTML by class or tag.\n"
                    "2. Match font families, sizes, weights, colors, spacing, and borders exactly as in the form.\n"
                    "3. .vf-field must include:\n"
                    "   display:inline-block; min-width:140px; border-bottom:1.5px solid #111;\n"
                    "   font-family:inherit; font-size:inherit; padding:2px 4px; vertical-align:bottom;\n"
                    "4. No @import, no external URLs — fully self-contained.\n"
                    "5. Add body { width:794px; margin:0 auto; background:#fff; color:#111; "
                    "font-family:Arial,sans-serif; font-size:13px; padding:24px; box-sizing:border-box; }\n"
                )},
            ],
        }],
    )

    raw = response.choices[0].message.content.strip()
    raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.IGNORECASE)
    raw = re.sub(r'\s*```$', '', raw)

    try:
        result = json.loads(raw)
        html   = result.get('html', '')
        css    = result.get('css',  '')
    except (json.JSONDecodeError, ValueError):
        # Fallback: treat the whole response as HTML, empty CSS
        html = raw
        css  = ''

    return JsonResponse({"html": html, "css": css})


@csrf_exempt
@require_POST
def desktop_match(request):
    """Receive transcript + list of field labels, return which field matches and the extracted value."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    transcript  = data.get("transcript", "").strip()
    fields      = data.get("fields", [])
    mode        = data.get("mode", "browser")

    if not transcript:
        return JsonResponse({"error": "No transcript"}, status=400)

    if not fields:
        # No fields known — just extract the value from speech
        response = _openai().chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=80,
            messages=[{
                "role": "user",
                "content": (
                    f'Extract ONLY the value to type from: "{transcript}"\n'
                    "Examples: 'my name is Shorya' → Shorya, "
                    "'email is x@y.com' → x@y.com\n"
                    "Return ONLY the value, nothing else."
                ),
            }],
        )
        value = response.choices[0].message.content.strip()
        return JsonResponse({"field_label": "", "value": value})

    fields_str = ", ".join(f'"{f}"' for f in fields)
    response = _openai().chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=150,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a form-filling assistant. Given user speech and a list of form field labels, "
                    "identify which field the user is filling and extract the value.\n"
                    f"Available fields: [{fields_str}]\n"
                    "Return ONLY a JSON object — no markdown, no extra text:\n"
                    '{"field_label": "<exact matching label from the list>", "value": "<extracted value>"}\n'
                    "Rules:\n"
                    "- Match semantically: 'my name is John' → field_label='Name', value='John'\n"
                    "- field_label must be one of the available fields exactly as written\n"
                    "- If truly ambiguous, pick the first plausible field\n"
                    "- value must be null only if nothing can be extracted"
                ),
            },
            {"role": "user", "content": transcript},
        ],
    )
    try:
        result = _extract_json(response.choices[0].message.content)
    except Exception:
        result = {"field_label": fields[0], "value": transcript}

    return JsonResponse(result)


@csrf_exempt
@require_POST
def desktop_fill_field(request):
    """Single endpoint for the desktop extension.
    Receives audio + field metadata, transcribes and extracts the value in one shot."""
    audio      = request.FILES.get('audio')
    field_name = request.POST.get('field', '').strip()
    field_type = request.POST.get('field_type', 'text').strip()

    if not audio:
        return JsonResponse({'error': 'No audio file'}, status=400)

    # Transcribe
    result = _openai().audio.transcriptions.create(
        model='whisper-1',
        file=(audio.name, audio.read(), audio.content_type),
    )
    transcript = result.text.strip()

    if not transcript:
        return JsonResponse({'transcript': '', 'value': None, 'done': False,
                             'reply': "I didn't catch that — please try again."})

    # Skip detection
    lower = transcript.lower()
    SKIP  = ['skip', 'skip this', 'skip this field', 'next field', 'move on', 'leave blank']
    if any(p in lower for p in SKIP):
        return JsonResponse({'transcript': transcript, 'value': None,
                             'done': True, 'reply': 'Field skipped.', 'skipped': True})

    # Parse with LLM (field_name may be empty for generic desktop forms)
    prompt = SYSTEM_PROMPT.format(
        field_name=field_name or 'this field',
        field_type=field_type,
    )
    llm_res = _openai().chat.completions.create(
        model='gpt-4o-mini',
        max_tokens=200,
        messages=[
            {'role': 'system', 'content': prompt},
            {'role': 'user',   'content': transcript},
        ],
    )
    try:
        parsed = _extract_json(llm_res.choices[0].message.content)
    except Exception:
        parsed = {'value': transcript, 'reply': 'Got it.', 'done': True}

    parsed['transcript'] = transcript
    return JsonResponse(parsed)


def api_get_filled_form(request, pk):
    form = get_object_or_404(FilledForm, pk=pk)
    return JsonResponse({
        "id":         form.pk,
        "title":      form.form_title,
        "fields":     form.form_data,
        "image_data": form.image_data,
        "created_at": form.created_at.strftime("%d %b %Y, %H:%M"),
        "profile":    form.profile.profile_name if form.profile else None,
    })


def saved_forms(request):
    forms = FilledForm.objects.select_related('profile').order_by('-created_at')
    return render(request, 'fill/saved_forms.html', {'forms': forms})


def api_profiles(request):
    """Return all profiles for the profile picker."""
    profiles = list(
        UserProfile.objects.values('id', 'profile_name', 'relation', 'full_name')
                           .order_by('-updated_at')
    )
    return JsonResponse({"profiles": profiles})


@csrf_exempt
@require_POST
def api_auto_fill(request):
    """Use AI to match form fields to profile values and return pre-filled answers."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    profile_id = data.get('profile_id')
    fields     = data.get('fields', [])

    try:
        profile = UserProfile.objects.get(pk=int(profile_id))
    except (UserProfile.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"filled": {}, "profile_name": ""})

    profile_data = _profile_to_dict(profile)
    if not profile_data:
        return JsonResponse({"filled": {}, "profile_name": profile.profile_name})

    field_labels = [f.get('label', f.get('name', '')) for f in fields]

    response = _openai().chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=700,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a form-filling assistant. Match each form field label to the "
                    "best value from the user profile below.\n"
                    "Return ONLY a JSON object — no markdown, no extra text:\n"
                    '{"Field Label": "matched value or null", ...}\n\n'
                    "Rules:\n"
                    "- Match semantically (e.g. 'Patient Name' → Full Name, "
                    "'Mobile' → Phone Number, 'DOB' → Date of Birth, "
                    "'Reg. No.' → Registration Number)\n"
                    "- Return null if no reasonable match exists or profile value is empty\n"
                    "- Never fabricate or infer values — only use exact profile values\n"
                    "- For address fields use the full profile Address value"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Profile:\n{json.dumps(profile_data, indent=2)}\n\n"
                    f"Form fields:\n{json.dumps(field_labels)}"
                ),
            },
        ],
    )

    raw = response.choices[0].message.content
    try:
        filled = _extract_json(raw)
        filled = {k: v for k, v in filled.items() if v}
    except Exception:
        filled = {}

    return JsonResponse({"filled": filled, "profile_name": profile.profile_name})


@csrf_exempt
@require_POST
def api_create_session(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    session = FormSession.objects.create(
        title=data.get('title', 'Form'),
        fields=data.get('fields', []),
        image_data=data.get('image_data', ''),
        profile_id=data.get('profile_id') or None,
    )
    return JsonResponse({'id': session.pk})


def api_get_session(request, pk):
    session = get_object_or_404(FormSession, pk=pk)
    return JsonResponse({
        'id':         session.pk,
        'title':      session.title,
        'fields':     session.fields,
        'image_data': session.image_data,
        'profile_id': session.profile_id,
    })


@csrf_exempt
def api_update_session(request, pk):
    if request.method not in ('PATCH', 'POST'):
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    session = get_object_or_404(FormSession, pk=pk)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    if 'fields' in data:
        session.fields = data['fields']
    if 'profile_id' in data:
        session.profile_id = data.get('profile_id') or None
    session.save()
    return JsonResponse({'ok': True})


@csrf_exempt
@require_POST
def api_finalize_session(request, pk):
    """Convert an active FormSession into a permanent FilledForm record."""
    session = get_object_or_404(FormSession, pk=pk)
    profile = None
    if session.profile_id:
        try:
            profile = UserProfile.objects.get(pk=session.profile_id)
        except UserProfile.DoesNotExist:
            pass
    filled = FilledForm.objects.create(
        profile=profile,
        form_title=session.title,
        form_data=session.fields,
        image_data=session.image_data,
    )
    return JsonResponse({'id': filled.pk, 'saved': True})


@csrf_exempt
@require_POST
def api_save_form(request):
    """Persist a completed form to FilledForm."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    profile = None
    pid = data.get('profile_id')
    if pid:
        try:
            profile = UserProfile.objects.get(pk=int(pid))
        except (UserProfile.DoesNotExist, ValueError):
            pass

    saved = FilledForm.objects.create(
        profile=profile,
        form_title=data.get('title', 'Untitled Form'),
        form_data=data.get('fields', []),
        image_data=data.get('image_data', ''),
    )
    return JsonResponse({"id": saved.pk, "saved": True})

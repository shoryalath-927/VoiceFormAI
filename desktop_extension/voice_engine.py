# desktop_extension/voice_engine.py
import os
import re
import ssl
import certifi
import numpy as np
import tempfile
import scipy.io.wavfile as wav

ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())

_local_model = None

_HINGLISH_PROMPT = (
    "Hinglish conversation mixing Hindi and English. "
    "Write ALL words in Roman English letters only. "
    "Never use Devanagari, Arabic, Urdu, or any non-Latin script. "
    "IMPORTANT: Write email addresses in standard format with @ and dots, e.g. john123@gmail.com "
    "IMPORTANT: Write web URLs with dots, e.g. example.com or www.google.com "
    "Hindi words in Roman: aap, main, kya, hai, hain, theek, nahi, haan, "
    "yaar, bhai, kal, abhi, karo, bilkul, accha, matlab, suno, dekho, chal, bas. "
    "Example: 'haan bhai how are you yaar' "
    "Example: 'main theek hoon aap batao' "
    "Example: 'kal milte hain okay' "
    "Example: 'my email is user123@gmail.com' "
    "Example: 'contact me at john.doe@company.org' "
)

# ---------------------------------------------------------------------------
# Context-aware normalization
# ---------------------------------------------------------------------------

_NORMALIZE_SYSTEM_PROMPT = """\
You are a speech-to-text post-processor for a smart form-filling assistant.
The input is a raw Whisper transcription of spoken English (possibly Hinglish).
Your job: return the text exactly as the user intended to TYPE it, using context
to decide when spoken words represent symbols vs. ordinary speech.

RULES — apply only when context clearly supports it:

@ SYMBOL
  Use @ only for email addresses.
  • "foo at gmail dot com"            → foo@gmail.com
  • "contact me at john at acme dot org" → contact me at john@acme.org
  • "interest at the rate of 6%"      → keep: "interest at the rate of 6%"
  • "meeting at 3pm"                  → keep: "meeting at 3pm"
  • "she is at home"                  → keep: "she is at home"

DOT / PERIOD
  Use . only for URLs, emails, or decimals.
  • "example dot com"                 → example.com
  • "three point five"                → 3.5
  • "connect the dots"                → keep: "connect the dots"
  • "full stop" / "period" at end     → .

NUMBERS & REPETITION
  • "double 2" / "double two" in phone/ID/code context → 22
  • "triple 5" in phone/ID context    → 555
  • "double" in math/general context  → keep: "double"
  • "doubles two" (math)              → keep: "doubles two" or "2 times two"
  • Spelled-out digits in phone/ID: "nine two seven" → 927  (only when clearly part of a number sequence)
  • Number words in addresses: "twenty three" → 23

PERCENT / CURRENCY
  • "six percent" / "6 percent"       → 6%
  • "five dollars" / "dollar five"    → $5
  • "fifty rupees"                    → ₹50

OTHER SYMBOLS (only when clearly dictating)
  • "hash" / "hashtag" / "pound sign" → #
  • "underscore"                      → _
  • "forward slash"                   → /
  • "hyphen" / "dash" in ID/phone     → -
  • "plus" in phone (country code)    → +
  • "asterisk" / "star"               → *

GENERAL RULE: when in doubt, keep the original words — do not over-convert.

Return ONLY the corrected text. No explanation, no quotes around the output.\
"""

_TLDS = r'(?:com|net|org|in|io|co|edu|gov|us|uk|ca|au|de|fr|jp|me|app|dev|ai|info|biz)'


def _llm_normalize(text: str) -> str:
    """Contextually normalize spoken text via GPT-4o-mini. Returns original on failure."""
    try:
        import openai
        client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": _NORMALIZE_SYSTEM_PROMPT},
                {"role": "user",   "content": text},
            ],
            temperature=0,
            max_tokens=500,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"LLM normalization failed, using regex fallback: {e}")
        return _regex_normalize_fallback(text)


def _regex_normalize_fallback(text: str) -> str:
    """
    Conservative regex fallback used only when the LLM is unavailable.
    Only converts patterns that are unambiguous (email + URL forms).
    """
    # "foo at gmail dot com" / "foo at gmail.com" — strict email shape only
    email_re = re.compile(
        rf'(\S+)\s+(?:at|@)\s+(\S+)\s+(?:dot|\.)\s+({_TLDS})\b',
        re.IGNORECASE,
    )
    text = email_re.sub(lambda m: f"{m.group(1)}@{m.group(2)}.{m.group(3).lower()}", text)

    # "word dot tld" URLs (only known TLDs to avoid false positives)
    text = re.sub(rf'(\w)\s+dot\s+({_TLDS})\b', r'\1.\2', text, flags=re.IGNORECASE)

    return text


def _normalize_transcription(text: str) -> str:
    return _llm_normalize(text)


def _get_local_model():
    global _local_model
    if _local_model is None:
        import whisper
        print("Loading Whisper model...")
        _local_model = whisper.load_model("base")
        print("Whisper ready ✓")
    return _local_model


def _remove_non_roman(text: str) -> str:
    cleaned = re.sub(r'[^\x00-\x7F]+', '', text)
    return re.sub(r'  +', ' ', cleaned).strip()


def _basic_cleanup(text: str) -> str:
    text = re.sub(r'([.?!])([A-Z])', r'\1 \2', text)
    text = re.sub(r'  +', ' ', text)
    return (text[0].upper() + text[1:]).strip() if text else text


def transcribe_audio(audio: np.ndarray, sample_rate: int = 16000) -> str:
    """
    Transcribe via OpenAI Whisper API first (best Hinglish accuracy).
    Falls back to local base model if the API is unavailable.
    """
    with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp:
        wav.write(tmp.name, sample_rate, (audio * 32767).astype(np.int16))
        wav_path = tmp.name

    text = _transcribe_api(wav_path) or _transcribe_local(wav_path)
    text = _normalize_transcription(text)
    text = _remove_non_roman(text)
    text = _basic_cleanup(text)
    print(f"📝 Heard: {text}")
    return text


def _transcribe_api(wav_path: str) -> str:
    """OpenAI whisper-1 API — much more accurate for Hinglish than local base."""
    try:
        import openai
        client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
        with open(wav_path, 'rb') as f:
            result = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                prompt=_HINGLISH_PROMPT,
            )
        return result.text.strip()
    except Exception as e:
        print(f"API transcription failed, using local model: {e}")
        return ""


def _transcribe_local(wav_path: str) -> str:
    """Local Whisper base model fallback."""
    try:
        result = _get_local_model().transcribe(
            wav_path,
            language=None,
            fp16=False,
            initial_prompt=_HINGLISH_PROMPT,
        )
        return result['text'].strip()
    except Exception as e:
        print(f"Local transcription failed: {e}")
        return ""


def listen_until_silence(
    silence_ms: int = 1500,
    min_speech_ms: int = 300,
    timeout_ms: int = 30000,
    threshold: float = 0.02,
) -> str:
    import sounddevice as sd
    sample_rate   = 16000
    chunk_ms      = 100
    chunk_samples = sample_rate * chunk_ms // 1000

    need_speech  = min_speech_ms // chunk_ms
    need_silence = silence_ms    // chunk_ms
    max_chunks   = timeout_ms    // chunk_ms

    frames        = []
    speech_chunks = 0
    silent_chunks = 0

    print("🎤 Listening...")
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype='float32') as stream:
        for _ in range(max_chunks):
            chunk, _ = stream.read(chunk_samples)
            frames.append(chunk.copy())

            rms = float(np.sqrt(np.mean(chunk ** 2)))
            if rms >= threshold:
                speech_chunks += 1
                silent_chunks  = 0
            else:
                silent_chunks += 1

            if speech_chunks >= need_speech and silent_chunks >= need_silence:
                break

    print("✅ Done recording")
    if not frames:
        return ''
    return transcribe_audio(np.concatenate(frames).flatten(), sample_rate)

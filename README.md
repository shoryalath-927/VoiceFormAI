# VoiceForm AI

A voice-powered form filling assistant that lets you fill web forms hands-free using natural speech.

## Features

- **Voice-to-Form**: Speak naturally and watch form fields populate automatically
- **Web App**: Django-powered interface for managing and filling forms
- **Desktop Extension**: Floating overlay widget that works on top of any website
- **System Tray**: Lightweight tray app for quick access to the web app and desktop floater
- **Screen Detection**: Automatically detects form fields on screen

## Project Structure

```
forms/
├── launcher.py              # Entry point — starts Django and tray icon
├── desktop_extension/       # PyQt6 floating widget and voice engine
│   ├── main.py
│   ├── floating_widget.py
│   ├── voice_engine.py
│   ├── field_filler.py
│   ├── screen_detector.py
│   └── permissions.py
├── speech/                  # Django backend
│   ├── manage.py
│   └── fill/                # Core Django app
├── home.html                # Landing page
├── fill.html                # Form filling interface
├── forms.html               # Form library
├── review.html              # Review page
└── requirements_desktop.txt # Desktop extension dependencies
```

## Requirements

- Python 3.10+
- PyQt6
- Django
- OpenAI API key (for speech transcription)

Install dependencies:

```bash
pip install -r requirements_desktop.txt
```

## Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/shoryalath-927/VoiceFormAi.git
   cd VoiceFormAi
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements_desktop.txt
   ```

3. Add your API key to `speech/.env`:
   ```
   OPENAI_API_KEY=your_key_here
   ```

4. Run database migrations:
   ```bash
   cd speech
   python manage.py migrate
   cd ..
   ```

## Running the App

```bash
python launcher.py
```

This starts the Django server in the background and shows a system tray icon. Right-click the tray icon to:
- Open the web app at `http://127.0.0.1:8000`
- Launch the floating desktop overlay

## How It Works

1. Open a form in any browser
2. Launch the floating widget from the tray icon
3. Click a field on the page and speak — the widget transcribes your voice and fills the field
4. The Django backend handles form session management and review

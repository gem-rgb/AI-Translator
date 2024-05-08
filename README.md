# Private Conversation Translator

Local-only conversation translation app for personal use. It connects to your
Telegram account on your machine, loads channel history through the Telegram
API, or lets you paste a transcript export, then translates messages as you
scroll and keeps live updates inside the desktop browser session.

## What It Does

- Signs in through Telethon with your Telegram API credentials
- Shows channels available to the current account
- Loads older messages when you scroll upward
- Streams new posts and edits into the active channel view
- Lets you pick a target translation language
- Lets you tune translation style, domain, router mode, and provider
- Imports pasted transcripts or chat exports as source material
- Loads transcript files directly in the browser before import, including `.txt`, `.md`, `.vtt`, `.srt`, and `.json`
- Stores the Telegram session locally so you do not re-authenticate every time

## Multimodal API

The backend now exposes a multimodal surface that can grow into the larger
product scope without rewriting the core translator:

- `POST /api/translate` for single-text translation with style, domain, and memory hints
- `POST /api/translate/batch` for batch translation jobs
- `POST /api/transcribe` for audio transcription plus optional translation
- `POST /api/speak` for text-to-speech output
- `GET /api/metrics` for provider latency, cache, and memory snapshots
- `WS /ws/translate/live` for realtime translation streams
- Billing and access controls in the sidebar for plan settings, quota tracking, and local API keys

Optional providers are loaded lazily, so the app still starts when Whisper,
Vosk, Coqui TTS, OpenAI, or DeepL are not installed or not configured.

## Requirements

- Python 3.10+
- Node.js 18+
- Telegram API ID and API hash from `my.telegram.org`
- Optional: API keys or local models for OpenAI, DeepL, Whisper, Vosk, or Coqui TTS

## Local Setup

1. Create and activate a Python virtual environment:

```bash
python -m venv .venv
.venv\Scripts\activate
```

2. Install Python dependencies:

```bash
pip install -r requirements.txt
```

3. Install frontend dependencies:

```bash
npm install
```

4. Start the app:

```bash
npm run dev
```

That starts:

- the FastAPI backend on `http://127.0.0.1:8000`
- the React frontend on `http://127.0.0.1:5173`

## Telegram Login Flow

On first run:

1. Enter your Telegram `API ID` and `API hash`
2. Enter your phone number
3. Request the login code
4. Enter the code Telegram sends you
5. If you use two-factor authentication, enter your password

You can also skip Telegram entirely and paste a transcript export into the
Transcript import panel. That keeps the app useful for offline chat logs and
other user-provided conversation text.

The session file is stored locally under:

```text
%USERPROFILE%\.translator\telegram\
```

## Serving The Built App

If you want the backend to serve the compiled React app directly:

```bash
npm run build
python main.py
```

When `web/dist` exists, `main.py` serves the built frontend from the same
local server.

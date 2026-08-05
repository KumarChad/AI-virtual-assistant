## Local setup

### Backend

Run the API with:

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The backend now defaults to a local SQLite database at `assistant.db`.

Optional environment variables:

- `DATABASE_URL` to point at another database.
- `CORS_ORIGINS` to override the allowed frontend origins.
- `ENABLE_WIKIPEDIA_LOOKUPS=0` to disable live Wikipedia lookups.
- `SECRET_KEY` to replace the development JWT secret.
- `OPENAI_API_KEY` to enable full chatbot responses through the OpenAI API.
- `OPENAI_MODEL` to choose the model used for chat (an OpenAI model name, or whatever name your local server expects, e.g. `llama3.1` for Ollama).
- `OPENAI_BASE_URL` to use a locally hosted model instead of OpenAI's cloud API. Point it at any OpenAI-compatible server — e.g. `http://localhost:11434/v1` for [Ollama](https://ollama.com), or the local address LM Studio/vLLM/llama.cpp's server prints when it starts. With this set, `OPENAI_API_KEY` is optional (most local servers ignore it).
- `OPENAI_TIMEOUT_SECONDS` to cap how long LLM-backed responses can block.
- `SLOW_REQUEST_LOG_SECONDS` to log requests that take longer than the threshold.
- `WIKIPEDIA_TIMEOUT_SECONDS` to cap how long a Wikipedia lookup can block a worker thread (default `8`).
- `MAX_MATH_EXPONENT` / `MAX_MATH_EXPRESSION_LENGTH` to bound how large a math question the local calculator will attempt (guards against expressions like `9**9**9` that are cheap to type but explosive to evaluate).
- `COOKIE_SECURE=1` to mark the auth cookie `Secure` once the app is served over HTTPS.

### Frontend

Run the React app with:

```bash
cd ai-assistant
npm start
```

If you need a different API URL, set `REACT_APP_API_BASE_URL` before starting the frontend.

### Notes

- Speech transcription uses `SpeechRecognition`. Offline transcription needs `pocketsphinx`; otherwise it falls back to the Google recognizer if internet access is available. If `ffmpeg` isn't installed, `/transcribe/` now returns a clear 503 instead of a raw server error.
- Wikipedia lookups and oversized math expressions (e.g. `9**9**9`) used to be able to hang a worker thread indefinitely; both now fail fast (`WIKIPEDIA_TIMEOUT_SECONDS`, `MAX_MATH_EXPONENT`). If the backend still ever feels "stuck," restart the running `uvicorn` process.
- Without `OPENAI_API_KEY` or `OPENAI_BASE_URL`, the assistant still supports conversation history, alarms, time/date, math, and reference-backed answers through the built-in local fallback mode (rule-based logic, not a model). Chat responses report which path answered via `mode`: `openai` (cloud), `local_llm` (your self-hosted model), or `local` (the rule-based fallback).
- Browser notifications use the Web Notifications API, which shows OS-level notifications through the browser after the user grants permission.
- Alarm reminders currently fire at the alarm time, and calendar reminders fire around 1 hour before, 30 minutes before, and when the event starts.
- Notification reminders are designed for when the web app is open in the browser. They are not a full push-notification service when the browser is completely closed.
- `proj.py` looks like a separate resume-processing experiment and was left untouched.

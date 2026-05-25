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
- `OPENAI_MODEL` to choose the OpenAI model used for chat.
- `OPENAI_TIMEOUT_SECONDS` to cap how long OpenAI-backed responses can block.
- `SLOW_REQUEST_LOG_SECONDS` to log requests that take longer than the threshold.

### Frontend

Run the React app with:

```bash
cd ai-assistant
npm start
```

If you need a different API URL, set `REACT_APP_API_BASE_URL` before starting the frontend.

### Notes

- Speech transcription uses `SpeechRecognition`. Offline transcription needs `pocketsphinx`; otherwise it falls back to the Google recognizer if internet access is available.
- If the backend ever feels "stuck", restart the running `uvicorn` process. A previously wedged server on `127.0.0.1:8000` can keep serving the old blocked state until it is restarted.
- Without `OPENAI_API_KEY`, the assistant still supports conversation history, alarms, time/date, math, and reference-backed answers through the local fallback mode.
- Browser notifications use the Web Notifications API, which shows OS-level notifications through the browser after the user grants permission.
- Alarm reminders currently fire at the alarm time, and calendar reminders fire around 1 hour before, 30 minutes before, and when the event starts.
- Notification reminders are designed for when the web app is open in the browser. They are not a full push-notification service when the browser is completely closed.
- `proj.py` looks like a separate resume-processing experiment and was left untouched.

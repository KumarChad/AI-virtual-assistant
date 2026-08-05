import logging
import os
import re
import socket
from time import perf_counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

import ffmpeg
import jwt
import socketio
import wikipedia
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWTError
from passlib.context import CryptContext
from pydantic import BaseModel, field_validator
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from database import Base, engine, sessionlocal
from models import Alarm, CalendarEvent, ChatMessage, User

try:
    import speech_recognition as sr
except ImportError:  # pragma: no cover - optional runtime dependency
    sr = None

try:
    import sympy
except ImportError:  # pragma: no cover - optional runtime dependency
    sympy = None

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - optional runtime dependency
    OpenAI = None


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-please-use-env")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
ENABLE_WIKIPEDIA_LOOKUPS = os.getenv("ENABLE_WIKIPEDIA_LOOKUPS", "1") == "1"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "20"))
# Point this at any OpenAI-compatible server (Ollama, LM Studio, vLLM,
# llama.cpp's server, text-generation-webui, ...) to use a locally hosted
# model instead of OpenAI's cloud API, e.g. http://localhost:11434/v1 for
# Ollama. Leave unset to talk to OpenAI directly.
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL") or None
# Most local model servers ignore the API key entirely but the OpenAI SDK
# still requires a non-empty string to be passed.
LOCAL_MODEL_PLACEHOLDER_API_KEY = "local-model"
# Used to label responses so the frontend/logs can tell OpenAI's cloud API
# apart from a self-hosted model without leaking the base URL itself.
LLM_MODE_LABEL = "local_llm" if OPENAI_BASE_URL else "openai"
CHAT_HISTORY_LIMIT = int(os.getenv("CHAT_HISTORY_LIMIT", "12"))
SLOW_REQUEST_LOG_SECONDS = float(os.getenv("SLOW_REQUEST_LOG_SECONDS", "1.0"))
TEMP_DIR = Path(os.getenv("TEMP_AUDIO_DIR", "temp"))
TEMP_DIR.mkdir(parents=True, exist_ok=True)
_openai_client = None

# Third-party lookups (Wikipedia) go through plain `requests` calls with no
# explicit timeout, which can hang a worker thread indefinitely on a slow or
# dead connection. Set a process-wide socket timeout so those calls fail fast
# instead of tying up the backend's threadpool.
WIKIPEDIA_TIMEOUT_SECONDS = float(os.getenv("WIKIPEDIA_TIMEOUT_SECONDS", "8"))
socket.setdefaulttimeout(WIKIPEDIA_TIMEOUT_SECONDS)

# Reject math expressions that are technically valid but computationally
# explosive (e.g. "9**9**9"), which would otherwise hang the worker thread
# handling the request.
MAX_MATH_EXPRESSION_LENGTH = int(os.getenv("MAX_MATH_EXPRESSION_LENGTH", "64"))
MAX_MATH_EXPONENT = int(os.getenv("MAX_MATH_EXPONENT", "12"))

# Cookies are not marked Secure by default so login works over plain HTTP in
# local development. Set COOKIE_SECURE=1 once the app is served over HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def parse_cors_origins() -> list[str]:
    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001,http://localhost:5173,http://127.0.0.1:5173",
    )
    return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]


class GenerateRequest(BaseModel):
    prompt: str


class QuestionRequest(BaseModel):
    question: str


class AlarmCreate(BaseModel):
    time: str
    label: str = "Alarm"

    @field_validator("time")
    @classmethod
    def validate_time_format(cls, value: str) -> str:
        return normalize_clock_time(value)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("label cannot be empty")
        return cleaned[:100]


class CalendarEventCreate(BaseModel):
    event_date: str
    event_time: str
    title: str
    details: str = ""

    @field_validator("event_date")
    @classmethod
    def validate_event_date(cls, value: str) -> str:
        return normalize_calendar_date(value)

    @field_validator("event_time")
    @classmethod
    def validate_event_time(cls, value: str) -> str:
        return normalize_clock_time(value)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title cannot be empty")
        return cleaned[:120]

    @field_validator("details")
    @classmethod
    def validate_details(cls, value: str) -> str:
        return value.strip()[:500]


class UserCreate(BaseModel):
    name: str
    email: str
    password: str

    @field_validator("name", "email", "password")
    @classmethod
    def validate_required_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("field cannot be empty")
        return cleaned


class UserLogin(BaseModel):
    name: str
    password: str

    @field_validator("name", "password")
    @classmethod
    def validate_login_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("field cannot be empty")
        return cleaned


Base.metadata.create_all(bind=engine)
pwd_context = CryptContext(schemes=["pbkdf2_sha256", "bcrypt"], deprecated="auto")
api = FastAPI(title="AI Virtual Assistant API")
api.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@api.middleware("http")
async def log_slow_requests(request: Request, call_next):
    started_at = perf_counter()
    response = await call_next(request)
    elapsed = perf_counter() - started_at
    if elapsed >= SLOW_REQUEST_LOG_SECONDS:
        logger.warning("%s %s took %.2fs", request.method, request.url.path, elapsed)
    return response

socket_manager = socketio.AsyncServer(async_mode="asgi", cors_allowed_origins=parse_cors_origins())
app = socketio.ASGIApp(socket_manager, other_asgi_app=api)

context_cache: list[dict[str, str]] = []


def get_db():
    db = sessionlocal()
    try:
        yield db
    finally:
        db.close()


def build_openai_client_kwargs(
    api_key: Optional[str],
    base_url: Optional[str],
    timeout: float,
) -> dict[str, object]:
    """Build kwargs for the OpenAI SDK client.

    With no base_url this talks to OpenAI's cloud API using a real api_key.
    With a base_url set, it targets any OpenAI-compatible server instead
    (Ollama, LM Studio, vLLM, llama.cpp's server, ...) and falls back to a
    placeholder api_key, since most local servers ignore it but the SDK
    still requires a non-empty string.
    """
    kwargs: dict[str, object] = {
        "api_key": api_key or LOCAL_MODEL_PLACEHOLDER_API_KEY,
        "timeout": timeout,
    }
    if base_url:
        kwargs["base_url"] = base_url
    return kwargs


def get_openai_client():
    global _openai_client
    # Enable the LLM-backed path if either a real OpenAI key is configured,
    # or a base_url points at a self-hosted, OpenAI-compatible model server.
    if not OPENAI_API_KEY and not OPENAI_BASE_URL:
        return None
    if OpenAI is None:
        return None
    if _openai_client is None:
        _openai_client = OpenAI(
            **build_openai_client_kwargs(OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_TIMEOUT_SECONDS)
        )
    return _openai_client


def normalize_clock_time(raw_value: str) -> str:
    value = re.sub(r"\s+", " ", raw_value.strip().replace(".", ":"))
    match = re.match(r"^(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>[APap][Mm])?$", value)
    if not match:
        raise ValueError("invalid time format, use HH:MM or HH:MM AM/PM")

    hour = int(match.group("hour"))
    minute = int(match.group("minute") or "0")
    ampm = match.group("ampm")

    if minute > 59:
        raise ValueError("minutes must be between 00 and 59")

    if ampm:
        ampm = ampm.lower()
        if hour < 1 or hour > 12:
            raise ValueError("12-hour clock values must use hours between 1 and 12")
        if ampm == "pm" and hour != 12:
            hour += 12
        if ampm == "am" and hour == 12:
            hour = 0
    elif hour > 23:
        raise ValueError("24-hour clock values must use hours between 0 and 23")

    return f"{hour:02d}:{minute:02d}"


def normalize_calendar_date(raw_value: str) -> str:
    value = raw_value.strip()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError("invalid date format, use YYYY-MM-DD") from exc


def serialize_alarm(alarm: Alarm) -> dict[str, object]:
    return {
        "id": alarm.id,
        "time": alarm.time,
        "label": alarm.label,
        "user_id": alarm.user_id,
        "created_at": alarm.created_at.isoformat() if alarm.created_at else None,
    }


def serialize_calendar_event(event: CalendarEvent) -> dict[str, object]:
    return {
        "id": event.id,
        "event_date": event.event_date,
        "event_time": event.event_time,
        "title": event.title,
        "details": event.details or "",
        "user_id": event.user_id,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def serialize_chat_message(message: ChatMessage) -> dict[str, object]:
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


def create_access_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def extract_token_from_request(request: Request) -> str:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")

    if token.startswith("Bearer "):
        return token.split(" ", 1)[1]
    return token


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    try:
        payload = jwt.decode(extract_token_from_request(request), SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")

        user = db.query(User).filter(User.id == int(user_id)).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
        return user
    except (PyJWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or expired token")


def cache_context(question: str, context: str) -> None:
    context_cache.append({"question": question, "context": context})
    if len(context_cache) > 10:
        context_cache.pop(0)


def find_cached_context(question: str) -> Optional[str]:
    normalized_question = question.lower().strip()
    for item in context_cache:
        if item["question"] == normalized_question:
            return item["context"]
    return None


def should_lookup_knowledge(question: str) -> bool:
    lowered = question.lower().strip()
    return lowered.startswith(("who ", "what ", "where ", "when ", "why ", "how ", "tell me about", "explain", "describe"))


def extract_lookup_query(question: str) -> str:
    cleaned = question.strip()
    cleaned = re.sub(
        r"^(who|what|where|when|why|how)\s+(is|was|are|were|do|does|did|can|could)\s+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"^(tell me about|explain|describe)\s+", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" ?")


def fetch_wikipedia_context(question: str) -> Optional[str]:
    if not ENABLE_WIKIPEDIA_LOOKUPS or not should_lookup_knowledge(question):
        return None

    cached_context = find_cached_context(question)
    if cached_context:
        return cached_context

    search_term = extract_lookup_query(question)
    if not search_term:
        return None

    try:
        summary = wikipedia.summary(search_term, sentences=3, auto_suggest=False)
    except wikipedia.DisambiguationError as exc:
        summary = wikipedia.summary(exc.options[0], sentences=3, auto_suggest=False) if exc.options else None
    except wikipedia.PageError:
        results = wikipedia.search(search_term, results=1)
        summary = wikipedia.summary(results[0], sentences=3, auto_suggest=False) if results else None
    except Exception as exc:  # pragma: no cover - depends on live network access
        logger.warning("Wikipedia lookup failed for %s: %s", search_term, exc)
        return None

    if summary:
        cache_context(question.lower().strip(), summary)
    return summary


def get_recent_chat_messages(db: Session, user_id: int, limit: int = CHAT_HISTORY_LIMIT) -> list[ChatMessage]:
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(messages))


def save_conversation_turn(db: Session, user_id: int, question: str, answer: str) -> tuple[ChatMessage, ChatMessage]:
    user_message = ChatMessage(user_id=user_id, role="user", content=question.strip())
    assistant_message = ChatMessage(user_id=user_id, role="assistant", content=answer.strip())
    db.add(user_message)
    db.add(assistant_message)
    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)
    return user_message, assistant_message


def list_user_alarms(db: Session, user_id: int) -> list[Alarm]:
    return db.query(Alarm).filter(Alarm.user_id == user_id).order_by(Alarm.time.asc(), Alarm.id.asc()).all()


def list_user_events(db: Session, user_id: int, event_date: Optional[str] = None) -> list[CalendarEvent]:
    query = db.query(CalendarEvent).filter(CalendarEvent.user_id == user_id)
    if event_date:
        query = query.filter(CalendarEvent.event_date == event_date)
    return query.order_by(CalendarEvent.event_date.asc(), CalendarEvent.event_time.asc(), CalendarEvent.id.asc()).all()


def format_alarm_summary(alarms: list[Alarm]) -> str:
    if not alarms:
        return "You do not have any alarms set right now."

    lines = [f"- {alarm.time}: {alarm.label}" for alarm in alarms]
    return "Here are your current alarms:\n" + "\n".join(lines)


def format_event_summary(events: list[CalendarEvent], date_hint: Optional[str] = None) -> str:
    if not events:
        if date_hint:
            return f"You do not have any calendar events on {date_hint}."
        return "You do not have any calendar events scheduled right now."

    lines = [f"- {event.event_date} at {event.event_time}: {event.title}" for event in events]
    return "Here are your calendar events:\n" + "\n".join(lines)


def parse_command(question: str) -> Optional[str]:
    lowered = question.lower()
    if any(
        keyword in lowered
        for keyword in (
            "set alarm",
            "create alarm",
            "set an alarm",
            "create an alarm",
            "set up an alarm",
            "set the alarm",
            "alarm for",
        )
    ):
        return "create_alarm"
    if re.search(r"\bwake me(?: up)?\b", lowered) and extract_alarm_time_from_text(question):
        return "create_alarm"
    if "remind me" in lowered and "calendar" not in lowered and extract_alarm_time_from_text(question):
        return "create_alarm"
    if any(keyword in lowered for keyword in ("delete alarm", "remove alarm", "delete the alarm", "remove the alarm")):
        return "delete_alarm"
    if any(
        keyword in lowered
        for keyword in (
            "create calendar event",
            "add calendar event",
            "add event",
            "create event",
            "schedule event",
            "schedule meeting",
            "add to calendar",
            "put this on my calendar",
            "put this in my calendar",
            "put on my calendar",
        )
    ):
        return "create_event"
    if any(
        keyword in lowered
        for keyword in (
            "show my calendar",
            "show calendar",
            "list calendar",
            "show my events",
            "show events",
            "list events",
            "what is on my calendar",
            "what's on my calendar",
            "what do i have on my calendar",
            "what events do i have",
            "what is on my schedule",
            "what's on my schedule",
        )
    ):
        return "list_events"
    if any(
        keyword in lowered
        for keyword in (
            "delete calendar event",
            "remove calendar event",
            "delete event",
            "remove event",
            "cancel event",
            "cancel meeting",
        )
    ):
        return "delete_event"
    return None


def extract_alarm_time_from_text(question: str) -> Optional[str]:
    patterns = (
        r"\b\d{1,2}[:.]\d{2}\s*[APap][Mm]\b",
        r"\b\d{1,2}\s*[APap][Mm]\b",
        r"\b\d{1,2}[:.]\d{2}\b",
    )
    for pattern in patterns:
        match = re.search(pattern, question, flags=re.IGNORECASE)
        if match:
            return normalize_clock_time(match.group(0))
    return None


def extract_alarm_label(question: str) -> str:
    match = re.search(r'(?:called|named|labelled)\s+["\']?(.+?)["\']?$', question, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()[:100]
    return "Alarm"


def parse_month_name_date(raw_value: str) -> Optional[str]:
    match = re.search(
        r"\b("
        + "|".join(MONTHS.keys())
        + r")\s+(\d{1,2})(?:,\s*(\d{4}))?\b",
        raw_value.lower(),
    )
    if not match:
        return None

    month = MONTHS[match.group(1)]
    day_number = int(match.group(2))
    year = int(match.group(3) or datetime.now().year)

    try:
        return date(year, month, day_number).isoformat()
    except ValueError:
        return None


def extract_event_date_from_text(question: str) -> Optional[str]:
    lowered = question.lower()
    today = date.today()

    if "day after tomorrow" in lowered:
        return (today + timedelta(days=2)).isoformat()
    if "tomorrow" in lowered:
        return (today + timedelta(days=1)).isoformat()
    if "today" in lowered:
        return today.isoformat()

    iso_match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", question)
    if iso_match:
        try:
            return normalize_calendar_date(iso_match.group(0))
        except ValueError:
            return None

    month_name_date = parse_month_name_date(question)
    if month_name_date:
        return month_name_date

    return None


def extract_event_title(question: str) -> str:
    quoted_match = re.search(r'"([^"]+)"|\'([^\']+)\'', question)
    if quoted_match:
        return (quoted_match.group(1) or quoted_match.group(2)).strip()[:120]

    for pattern in (
        r"(?:called|named|titled|about)\s+(.+)$",
        r"(?:for)\s+([A-Za-z0-9].+)$",
    ):
        match = re.search(pattern, question, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1).strip()
            candidate = re.sub(r"\b(on|at)\b.*$", "", candidate, flags=re.IGNORECASE).strip()
            if candidate:
                return candidate[:120]

    candidate = question
    candidate = re.sub(
        r"^(create|add|schedule|put)\s+(?:a\s+)?(?:calendar\s+)?(?:event|meeting)\s*",
        "",
        candidate,
        flags=re.IGNORECASE,
    )
    candidate = re.sub(r"\b(on|at)\b.*$", "", candidate, flags=re.IGNORECASE).strip(" ,.-")
    if candidate:
        return candidate[:120]
    return "Calendar event"


def delete_alarm_from_command(question: str, user: User, db: Session) -> str:
    id_match = re.search(r"\balarm\s+(\d+)\b", question, flags=re.IGNORECASE)
    target_alarm = None

    if id_match:
        target_alarm = db.query(Alarm).filter(Alarm.id == int(id_match.group(1)), Alarm.user_id == user.id).first()
    else:
        target_time = extract_alarm_time_from_text(question)
        target_label = extract_alarm_label(question)
        query = db.query(Alarm).filter(Alarm.user_id == user.id)
        if target_time:
            query = query.filter(Alarm.time == target_time)
        elif target_label != "Alarm":
            query = query.filter(Alarm.label.ilike(f"%{target_label}%"))
        target_alarm = query.order_by(Alarm.created_at.desc(), Alarm.id.desc()).first()

    if not target_alarm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alarm not found")

    label = target_alarm.label
    time = target_alarm.time
    db.delete(target_alarm)
    db.commit()
    return f"Deleted alarm '{label}' scheduled for {time}."


def create_event_from_command(question: str, user: User, db: Session) -> tuple[str, CalendarEvent]:
    event_date = extract_event_date_from_text(question)
    if not event_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not parse the event date. Use today, tomorrow, YYYY-MM-DD, or a month name like June 4.",
        )

    event_time = extract_alarm_time_from_text(question) or "09:00"
    title = extract_event_title(question)
    details = ""

    calendar_event = CalendarEvent(
        user_id=user.id,
        event_date=event_date,
        event_time=event_time,
        title=title,
        details=details,
    )
    db.add(calendar_event)
    db.commit()
    db.refresh(calendar_event)

    answer = f"Calendar event '{title}' is set for {event_date} at {event_time}."
    if not extract_alarm_time_from_text(question):
        answer += " I used 09:00 because no time was provided."
    return answer, calendar_event


def delete_event_from_command(question: str, user: User, db: Session) -> str:
    id_match = re.search(r"\bevent\s+(\d+)\b", question, flags=re.IGNORECASE)
    target_event = None

    if id_match:
        target_event = (
            db.query(CalendarEvent)
            .filter(CalendarEvent.id == int(id_match.group(1)), CalendarEvent.user_id == user.id)
            .first()
        )
    else:
        event_date = extract_event_date_from_text(question)
        event_time = extract_alarm_time_from_text(question)
        title = extract_event_title(question)
        query = db.query(CalendarEvent).filter(CalendarEvent.user_id == user.id)
        if event_date:
            query = query.filter(CalendarEvent.event_date == event_date)
        if event_time:
            query = query.filter(CalendarEvent.event_time == event_time)
        if title != "Calendar event":
            query = query.filter(CalendarEvent.title.ilike(f"%{title}%"))
        target_event = query.order_by(CalendarEvent.event_date.desc(), CalendarEvent.event_time.desc(), CalendarEvent.id.desc()).first()

    if not target_event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found")

    title = target_event.title
    event_date = target_event.event_date
    event_time = target_event.event_time
    db.delete(target_event)
    db.commit()
    return f"Deleted calendar event '{title}' on {event_date} at {event_time}."


def extract_math_expression(question: str) -> Optional[str]:
    lowered = question.lower().strip().rstrip("?")
    prefixes = ("what is ", "what's ", "calculate ", "compute ", "solve ")
    expression = lowered

    for prefix in prefixes:
        if expression.startswith(prefix):
            expression = expression[len(prefix):]
            break

    expression = expression.replace("^", "**")
    expression = re.sub(r"\bplus\b", "+", expression)
    expression = re.sub(r"\bminus\b", "-", expression)
    expression = re.sub(r"\btimes\b", "*", expression)
    expression = re.sub(r"\bmultiplied by\b", "*", expression)
    expression = re.sub(r"\bdivided by\b", "/", expression)
    expression = re.sub(r"\bover\b", "/", expression)
    expression = re.sub(r"\bmod\b", "%", expression)
    expression = expression.strip()

    if not expression or not any(char.isdigit() for char in expression):
        return None

    if not re.fullmatch(r"[\d\s\+\-\*\/\(\)\.\%\*]+", expression):
        return None

    return expression


def is_math_expression_too_complex(expression: str) -> bool:
    """Guard against expressions that are short to type but explosive to evaluate."""
    if len(expression) > MAX_MATH_EXPRESSION_LENGTH:
        return True

    # Chained exponentiation (e.g. "9**9**9") keeps each individual exponent
    # small while the actual result explodes, since "**" is right-associative
    # (9**9**9 == 9**(9**9) == 9**387420489). Only a single "**" is allowed.
    if expression.count("**") > 1:
        return True

    for exponent_match in re.finditer(r"\*\*\s*(-?\d+(?:\.\d+)?)", expression):
        try:
            exponent_value = abs(float(exponent_match.group(1)))
        except ValueError:
            return True
        if exponent_value > MAX_MATH_EXPONENT:
            return True

    return False


def answer_math_question(question: str) -> Optional[str]:
    if sympy is None:
        return None

    expression = extract_math_expression(question)
    if not expression:
        return None

    if is_math_expression_too_complex(expression):
        return "That expression is too large for me to calculate safely. Try smaller numbers."

    try:
        result = sympy.sympify(expression)
        simplified = sympy.simplify(result)
    except Exception:
        return None

    if getattr(simplified, "is_Integer", False):
        rendered = str(int(simplified))
    else:
        rendered = str(simplified.evalf() if hasattr(simplified, "evalf") else simplified)

    return f"The answer is {rendered}."


def format_knowledge_answer(question: str, context: str) -> str:
    lowered = question.lower().strip()
    if lowered.startswith("why "):
        prefix = "The short answer is:"
    elif lowered.startswith(("who ", "what ", "where ", "when ", "how ")):
        prefix = "Here is the direct answer:"
    else:
        prefix = "Here is what I found:"
    return f"{prefix} {context} If you want, I can explain it in simpler terms or go deeper."


def build_local_chat_response(
    question: str,
    user: Optional[User],
    history: list[ChatMessage],
    db: Optional[Session],
    precomputed_context: Optional[str] = None,
) -> dict[str, Optional[str]]:
    normalized = question.strip()
    lowered = normalized.lower()
    display_name = user.name if user else "there"

    if not normalized:
        return {"answer": "Please ask a question first.", "context": None}

    if lowered in {"hi", "hello", "hey", "hey there"}:
        return {
            "answer": f"Hey {display_name}! I am here. You can chat with me, ask questions, and manage your alarms or calendar.",
            "context": None,
        }

    if "how are you" in lowered:
        return {
            "answer": "I am doing well and ready to help. What do you want to work on?",
            "context": None,
        }

    if lowered.startswith(("thanks", "thank you", "ty")):
        return {
            "answer": "Any time. If you want, keep the conversation going and I will help with the next thing too.",
            "context": None,
        }

    if "who am i" in lowered:
        if user:
            return {"answer": f"You are logged in as {user.name}.", "context": None}
        return {"answer": "I do not know who you are yet because no user is attached to this request.", "context": None}

    if "what can you do" in lowered or lowered in {"help", "help me"}:
        return {
            "answer": (
                "I can chat with you naturally, answer straightforward questions, do simple math, tell you the time or date, "
                "manage alarms, manage calendar events, remember recent conversation in chat history, and use outside reference context when it helps."
            ),
            "context": None,
        }

    if "what did i just ask" in lowered or "what was my last question" in lowered:
        previous_user_messages = [message.content for message in history if message.role == "user"]
        if previous_user_messages:
            return {"answer": f'Your previous question was: "{previous_user_messages[-1]}"', "context": None}
        return {"answer": "You have not asked me anything earlier in this chat yet.", "context": None}

    if "what did you just say" in lowered or "what was your last answer" in lowered:
        previous_assistant_messages = [message.content for message in history if message.role == "assistant"]
        if previous_assistant_messages:
            return {"answer": f'My previous answer was: "{previous_assistant_messages[-1]}"', "context": None}
        return {"answer": "I have not answered anything earlier in this chat yet.", "context": None}

    if db and user and any(keyword in lowered for keyword in ("list alarms", "show alarms", "what alarms", "do i have any alarms")):
        return {"answer": format_alarm_summary(list_user_alarms(db, user.id)), "context": None}

    if db and user and any(
        keyword in lowered for keyword in ("show calendar", "show events", "what is on my calendar", "what's on my schedule")
    ):
        event_date = extract_event_date_from_text(normalized)
        return {"answer": format_event_summary(list_user_events(db, user.id, event_date), event_date), "context": None}

    math_answer = answer_math_question(normalized)
    if math_answer:
        return {"answer": math_answer, "context": None}

    if "time" in lowered and "alarm" not in lowered:
        return {"answer": f"The current local time is {datetime.now().strftime('%I:%M %p')}.", "context": None}

    if "date" in lowered or "day" in lowered:
        return {"answer": f"Today is {datetime.now().strftime('%A, %B %d, %Y')}.", "context": None}

    context = precomputed_context or fetch_wikipedia_context(normalized)
    if context:
        return {"answer": format_knowledge_answer(normalized, context), "context": context}

    return {
        "answer": (
            "I can carry a normal conversation now, but the strongest open-ended answers come from the optional LLM mode. "
            "Right now I can still help with direct questions, alarms, calendar events, time, date, math, and reference-backed answers."
        ),
        "context": None,
    }


def build_assistant_system_prompt(user: User, context: Optional[str]) -> str:
    parts = [
        "You are a warm, capable AI virtual assistant inside a personal productivity app.",
        "Speak conversationally and answer the user's question directly instead of summarizing reference text verbatim.",
        "If the answer is uncertain, say so plainly instead of making something up.",
        "Keep answers concise by default, but still feel natural and helpful.",
        "The assistant can help with alarms and calendar events as well as normal conversation.",
        f"The current local date and time is {datetime.now().strftime('%A, %B %d, %Y %I:%M %p')}.",
        f"The user's account name is {user.name}.",
    ]
    if context:
        parts.append(f"Helpful reference context you may use if it is relevant: {context}")
    return "\n".join(parts)


def generate_openai_chat_response(
    question: str,
    user: User,
    history: list[ChatMessage],
    context: Optional[str],
) -> Optional[str]:
    client = get_openai_client()
    if client is None:
        return None

    messages = [{"role": "system", "content": build_assistant_system_prompt(user, context)}]
    for message in history[-CHAT_HISTORY_LIMIT:]:
        messages.append({"role": message.role, "content": message.content})
    messages.append({"role": "user", "content": question})

    try:
        completion = client.chat.completions.create(model=OPENAI_MODEL, messages=messages)
        response_text = completion.choices[0].message.content or ""
        return response_text.strip() or None
    except Exception as exc:  # pragma: no cover - network/API dependent
        logger.warning("OpenAI chat generation failed: %s", exc)
        return None


def generate_public_response(prompt: str) -> dict[str, Optional[str]]:
    pseudo_user = User(name="guest", email="guest@example.com", password_hash="")
    if get_openai_client() is not None:
        context = fetch_wikipedia_context(prompt)
        llm_response = generate_openai_chat_response(prompt, pseudo_user, [], context)
        if llm_response:
            return {"answer": llm_response, "context": context, "mode": LLM_MODE_LABEL}

    local_response = build_local_chat_response(prompt, None, [], None)
    local_response["mode"] = "local"
    return local_response


def answer_chat_question(question: str, user: User, db: Session) -> dict[str, object]:
    history = get_recent_chat_messages(db, user.id)
    context = None

    if get_openai_client() is not None:
        context = fetch_wikipedia_context(question)
        llm_response = generate_openai_chat_response(question, user, history, context)
        if llm_response:
            answer = llm_response
            mode = LLM_MODE_LABEL
            context_used = context
        else:
            local_response = build_local_chat_response(question, user, history, db)
            answer = local_response["answer"] or ""
            mode = "local"
            context_used = local_response["context"]
    else:
        local_response = build_local_chat_response(question, user, history, db)
        answer = local_response["answer"] or ""
        mode = "local"
        context_used = local_response["context"]

    user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
    return {
        "answer": answer,
        "context_used": context_used,
        "mode": mode,
        "user_message": serialize_chat_message(user_message),
        "assistant_message": serialize_chat_message(assistant_message),
    }


def transcribe_audio_file(source_path: Path) -> str:
    if sr is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SpeechRecognition is not installed for this environment.",
        )

    wav_path = source_path.with_suffix(".wav")
    try:
        (
            ffmpeg.input(str(source_path))
            .output(str(wav_path), format="wav", ac=1, ar=16000)
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )
    except ffmpeg.Error as exc:
        logger.error("Audio conversion failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to convert uploaded audio.")
    except (FileNotFoundError, OSError) as exc:
        logger.error("ffmpeg binary not available: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audio conversion is unavailable because ffmpeg is not installed on the server.",
        )

    recognizer = sr.Recognizer()
    try:
        with sr.AudioFile(str(wav_path)) as audio_source:
            audio_data = recognizer.record(audio_source)
    except Exception as exc:
        logger.error("Audio parsing failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to read the uploaded audio.")
    finally:
        if wav_path.exists():
            wav_path.unlink()

    try:
        return recognizer.recognize_sphinx(audio_data)
    except sr.UnknownValueError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Could not understand the audio.")
    except sr.RequestError:
        try:
            return recognizer.recognize_google(audio_data)
        except sr.UnknownValueError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Could not understand the audio.")
        except sr.RequestError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Speech transcription needs PocketSphinx or internet access for the Google recognizer.",
            )


@api.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Server is running"}


@api.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@socket_manager.on("connect")
async def connect(sid, environ):
    logger.info("Client connected: %s", sid)
    logger.debug("Socket environ: %s", environ)


@socket_manager.on("disconnect")
async def disconnect(sid):
    logger.info("Client disconnected: %s", sid)


@socket_manager.on("offer")
async def handle_offer(sid, data):
    await socket_manager.emit("offer", data, skip_sid=sid)


@socket_manager.on("answer")
async def handle_answer(sid, data):
    await socket_manager.emit("answer", data, skip_sid=sid)


@socket_manager.on("ice-candidate")
async def handle_candidate(sid, data):
    await socket_manager.emit("ice-candidate", data, skip_sid=sid)


@api.post("/signup")
def signup(user: UserCreate, db: Session = Depends(get_db)) -> dict[str, str]:
    existing_user = db.query(User).filter((User.name == user.name) | (User.email == user.email)).first()
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User already exists")

    hashed_password = pwd_context.hash(user.password)
    new_user = User(name=user.name, email=user.email, password_hash=hashed_password)
    db.add(new_user)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User already exists")

    return {"message": "User created successfully"}


@api.post("/login")
def login(user: UserLogin, response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    db_user = db.query(User).filter(User.name == user.name).first()
    if not db_user or not pwd_context.verify(user.password, db_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid credentials")

    token = create_access_token(user_id=db_user.id)
    response.set_cookie(
        key="access_token",
        value=f"Bearer {token}",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    return {"message": "success", "access_token": token}


@api.post("/logout")
def logout(response: Response) -> dict[str, str]:
    response.delete_cookie("access_token")
    return {"message": "logged out"}


@api.get("/protected")
def protected_route(user: User = Depends(get_current_user)) -> dict[str, str]:
    return {"message": f"hello, {user.name}"}


@api.get("/alarms/")
def get_alarms(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, list[dict[str, object]]]:
    return {"alarms": [serialize_alarm(alarm) for alarm in list_user_alarms(db, user.id)]}


@api.post("/alarms/")
def create_alarm(
    alarm: AlarmCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    db_alarm = Alarm(time=alarm.time, label=alarm.label, user_id=user.id)
    db.add(db_alarm)
    db.commit()
    db.refresh(db_alarm)
    return {"message": "Alarm created successfully", "alarm": serialize_alarm(db_alarm)}


@api.delete("/alarms/{alarm_id}")
def delete_alarm(
    alarm_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    alarm = db.query(Alarm).filter(Alarm.id == alarm_id, Alarm.user_id == user.id).first()
    if not alarm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alarm not found")

    db.delete(alarm)
    db.commit()
    return {"message": "Alarm deleted successfully"}


@api.get("/calendar/events/")
def get_calendar_events(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, object]]]:
    return {"events": [serialize_calendar_event(event) for event in list_user_events(db, user.id)]}


@api.post("/calendar/events/")
def create_calendar_event(
    event: CalendarEventCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    db_event = CalendarEvent(
        user_id=user.id,
        event_date=event.event_date,
        event_time=event.event_time,
        title=event.title,
        details=event.details,
    )
    db.add(db_event)
    db.commit()
    db.refresh(db_event)
    return {"message": "Calendar event created successfully", "event": serialize_calendar_event(db_event)}


@api.put("/calendar/events/{event_id}")
def update_calendar_event(
    event_id: int,
    event: CalendarEventCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    db_event = db.query(CalendarEvent).filter(CalendarEvent.id == event_id, CalendarEvent.user_id == user.id).first()
    if not db_event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found")

    db_event.event_date = event.event_date
    db_event.event_time = event.event_time
    db_event.title = event.title
    db_event.details = event.details
    db.commit()
    db.refresh(db_event)
    return {"message": "Calendar event updated successfully", "event": serialize_calendar_event(db_event)}


@api.delete("/calendar/events/{event_id}")
def delete_calendar_event(
    event_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    db_event = db.query(CalendarEvent).filter(CalendarEvent.id == event_id, CalendarEvent.user_id == user.id).first()
    if not db_event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found")

    db.delete(db_event)
    db.commit()
    return {"message": "Calendar event deleted successfully"}


@api.get("/chat/history")
def get_chat_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, object]]]:
    messages = db.query(ChatMessage).filter(ChatMessage.user_id == user.id).order_by(ChatMessage.id.asc()).all()
    return {"messages": [serialize_chat_message(message) for message in messages]}


@api.delete("/chat/history")
def clear_chat_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    db.query(ChatMessage).filter(ChatMessage.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Chat history cleared"}


@api.post("/transcribe/")
async def transcribe_audio(file: UploadFile = File(...)) -> dict[str, str]:
    # file.filename is client-controlled; take only the basename so a crafted
    # name like "../../etc/passwd" can't write outside TEMP_DIR, and prefix
    # with a random token so concurrent uploads never collide.
    safe_filename = Path(file.filename or "recording").name or "recording"
    source_path = TEMP_DIR / f"{uuid4().hex}_{safe_filename}"
    with source_path.open("wb") as output_file:
        output_file.write(await file.read())

    try:
        transcription = await run_in_threadpool(transcribe_audio_file, source_path)
        return {"transcription": transcription}
    finally:
        if source_path.exists():
            source_path.unlink()


@api.post("/generate/")
def generate_response(request: GenerateRequest) -> dict[str, object]:
    result = generate_public_response(request.prompt)
    return {"response": result["answer"] or "", "mode": result["mode"], "context_used": result["context"]}


@api.post("/qa/")
def question_answering(
    request: QuestionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, object]:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="question is required")

    command = parse_command(question)

    try:
        if command == "create_alarm":
            parsed_time = extract_alarm_time_from_text(question)
            if not parsed_time:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Could not parse time. Use formats like 7:30 AM or 19:30.",
                )

            label = extract_alarm_label(question)
            db_alarm = Alarm(time=parsed_time, label=label, user_id=user.id)
            db.add(db_alarm)
            db.commit()
            db.refresh(db_alarm)
            answer = f"Alarm set for {parsed_time} called {label}."
            user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
            return {
                "answer": answer,
                "context_used": None,
                "mode": "local",
                "alarm": serialize_alarm(db_alarm),
                "user_message": serialize_chat_message(user_message),
                "assistant_message": serialize_chat_message(assistant_message),
            }

        if command == "delete_alarm":
            answer = delete_alarm_from_command(question, user, db)
            user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
            return {
                "answer": answer,
                "context_used": None,
                "mode": "local",
                "user_message": serialize_chat_message(user_message),
                "assistant_message": serialize_chat_message(assistant_message),
            }

        if command == "create_event":
            answer, calendar_event = create_event_from_command(question, user, db)
            user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
            return {
                "answer": answer,
                "context_used": None,
                "mode": "local",
                "event": serialize_calendar_event(calendar_event),
                "user_message": serialize_chat_message(user_message),
                "assistant_message": serialize_chat_message(assistant_message),
            }

        if command == "list_events":
            event_date = extract_event_date_from_text(question)
            answer = format_event_summary(list_user_events(db, user.id, event_date), event_date)
            user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
            return {
                "answer": answer,
                "context_used": None,
                "mode": "local",
                "user_message": serialize_chat_message(user_message),
                "assistant_message": serialize_chat_message(assistant_message),
            }

        if command == "delete_event":
            answer = delete_event_from_command(question, user, db)
            user_message, assistant_message = save_conversation_turn(db, user.id, question, answer)
            return {
                "answer": answer,
                "context_used": None,
                "mode": "local",
                "user_message": serialize_chat_message(user_message),
                "assistant_message": serialize_chat_message(assistant_message),
            }

        return answer_chat_question(question, user, db)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error while answering question: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database error")

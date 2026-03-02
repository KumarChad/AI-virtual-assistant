from fastapi import FastAPI, UploadFile, Form, Depends, HTTPException, Response, Request
from transformers import pipeline, WhisperProcessor, WhisperForConditionalGeneration, AutoModelForCausalLM, AutoTokenizer
from happytransformer import HappyTextToText, TTSettings
import torch
import socketio
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware
import logging
import wikipedia
from pydantic import BaseModel, field_validator
from scipy.io.wavfile import read as read_wav
import numpy as np
import ffmpeg
import soundfile as sf
import torchaudio
from rapidfuzz import process, fuzz
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from fastapi.security import OAuth2PasswordBearer
from uuid import UUID
from models import Alarm, User, USessions
from database import sessionlocal, engine
from passlib.context import CryptContext
import jwt
from jwt import PyJWTError
from typing import Optional
import re


logging.basicConfig(level=logging.DEBUG)

SECRET_KEY = "i love my mom very much"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

oauth_scheme = OAuth2PasswordBearer(tokenUrl="token")

class GenerateReq(BaseModel):
    prompt: str

class QA(BaseModel):
    question: str

class Alarm_create(BaseModel):
    time: str
    label: str

    @field_validator('time')
    def validate_time_format(cls, value):
        if not re.match(r'^\d{1,2}[.:]\d{2}\s?[APap][Mm]$', value):
            raise ValueError("invalid time format, use HH:MM")
        return value
    
class User_create(BaseModel):
    name: str
    email: str
    password: str

class User_login(BaseModel):
    name: str
    password: str

app = FastAPI()
context = []
Alarm.metadata.create_all(bind=engine)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

socketmanager = socketio.AsyncServer(async_mode='asgi', cors_allowed_origins=["http://localhost:3000", "http://localhost:8000"])
socket_app = socketio.ASGIApp(socketmanager, other_asgi_app=app)

temp_dir = Path("temp")
temp_dir.mkdir(exist_ok=True)

tokenizer = AutoTokenizer.from_pretrained("deepseek-ai/DeepSeek-R1-Distill-Llama-8B")

stt_model = WhisperForConditionalGeneration.from_pretrained("openai/whisper-medium")
stt_processor = WhisperProcessor.from_pretrained("openai/whisper-medium")
grammer_model = HappyTextToText("T5", "vennify/t5-base-grammar-correction")
ner_model = pipeline("ner", grouped_entities=True)
classify_model = pipeline("zero-shot-classification", model="facebook/bart-large-mnli")
# textgen_model = pipeline("text-generation", model="gpt2")
textgen_model = AutoModelForCausalLM.from_pretrained(
    "deepseek-ai/DeepSeek-R1-Distill-Llama-8B",
    device_map="cpu",
    torch_dtype=torch.float32,
)
tts_model = "tensorflowTTS screwed me"

def get_db():
    db=sessionlocal()
    try:
        yield db
    finally:
        db.close()

# socket stuff
@app.get("/")
def read_root():
    return {"message": "Server is running"}

@socketmanager.on("connect")
async def connect(sid, environ):
    print(f"Client connected: {sid}")
    logging.debug(f"Environ: {environ}")

@socketmanager.on("disconnect")
async def disconnect(sid):
    print(f"Client disconnected: {sid}")
    
@socketmanager.on("offer")
async def handle_offer(sid, data):
    print("recieved offer:", data)
    await socketmanager.emit("offer", data, skip_sid=sid)

@socketmanager.on("answer")
async def handle_answer(sid, data):
    print("recieved answer:", data)
    await socketmanager.emit("answer", data, skip_sid=sid)
    
@socketmanager.on("candidate")
async def handle_candidate(sid, data):
    print("recieved candidate:", data)
    await socketmanager.emit("candidate", data, skip_sid=sid)

#session stuff
def create_access_token(user_id: id):
    payload = {
        "sub": str(user_id),
        "exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return token

def get_current_user(request: Request, db: Session = Depends(get_db)):
    try:
        token = request.cookies.get("access_token")
        if not token:
            raise HTTPException(status_code=401, detail="not authenticated")
        
        if token.startswith("Bearer "):
            token = token.split(" ")[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: int = int(payload.get("sub"))
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=401, detail="Session not found")
        return user
    except (PyJWTError ,SQLAlchemyError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    
#signup stuff
@app.post("/signup")
async def signup(user: User_create, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.name == user.name).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already exists")
    
    hashed_password = pwd_context.hash(user.password)
    new_user = User(name=user.name, email=user.email, password_hash=hashed_password)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return{"message": "User created successfully"}

@app.post("/login")
async def login(user: User_login, response: Response, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.name == user.name).first()
    if not db_user:
        raise HTTPException(status_code=400, detail="inavlid credentials")
    
    if not pwd_context.verify(user.password, db_user.password_hash):
        raise HTTPException(status_code=400, detail="Invalid credentials")
    token = create_access_token(user_id=db_user.id)
    
    response.set_cookie(
        key="access_token",
        value=f"Bearer {token}",
        httponly=True,
        secure=False,
        samesite="Lax",
        max_age=1800
    )
    return {"message": "success", "access_token": token}

@app.get("/protected")
async def protected_route(request: Request):
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="not authenticated")
    
    try:
        token = token.split(" ")[1]
        payload= jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        return {"message": f"hello, {username}"}
    except PyJWTError:
        raise HTTPException(status_code=401, detail="invalid token")
    
# alarms stuff
@app.get("/alarms/")
async def get_alarm(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    alarms = db.query(Alarm).filter(Alarm.user_id == user.id).all()
    return {"alarms": alarms}

@app.post("/alarms/", response_model=dict)
async def create_alarm(alarm: Alarm_create, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db_alarm = Alarm(time=alarm.time, label = alarm.label, user_id=user.id)
    db.add(db_alarm)
    db.commit()
    db.refresh(db_alarm)
    return {"message": "Alarm created successfully", "alarm": db_alarm}

@app.delete("/alarms/{alarm_id}")
async def delete_alarm(alarm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    alarm = db.query(Alarm).filter(Alarm.id == alarm_id, Alarm.user_id == user.id).first()
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")
    db.delete(alarm)
    db.commit()
    return {"message": "Alarm deleted successfully"}

# assistant stuff
def extract_main_entity(question):
    entities = ner_model(question)
    main_entitites = [entity['word'] for entity in entities if entity['entity_group'] in ['PER', 'LOC', 'ORG']]
    return main_entitites

def fetch_context(prompt: str, entities: list) -> str:
    search = " ".join(entities)
    
    try:
        search_results = wikipedia.search(search, results=10)
        if not search_results:
            return "No relevent wikipedia context found for this question."
        
        print("\n",search_results,"\n")
        
        best_match = process.extractOne(prompt,search_results, scorer=fuzz.ratio)

        if best_match and best_match[1] > 70:
            page_title = best_match[0]
        else:
            page_title = search_results[0]

        try:
            page_summary = wikipedia.summary(page_title, sentences=7, auto_suggest=False)
            if len(page_summary.split(".")) < 3:
                logging.warning(f"short summary detected for {page_title}.")

            if len(entities) > 1:
                refined_search = [line for line in page_summary.split('\n') if any(entity in line for entity in entities)]
                if refined_search:
                    return " ".join(refined_search[:7])
            
            logging.debug(f"fetched summary for: {page_title}")
            return page_summary
        
        except wikipedia.DisambiguationError as e:
            logging.warning(f"disambiguation error: {e}. choosing first option.")
            first_option = e.options[0] if e.options else None
            if first_option:
                try:
                    return wikipedia.summary(first_option, sentences=15, auto_suggest=False)
                except wikipedia.DisambiguationError:
                    return f"the question is ambiguous. it may refer to: {', '.join(e.options[:5])}..."
                
        except wikipedia.PageError as e:
            return "the requested page does not exist"
    except Exception as e:
        return "An error occured"

def get_context(question: str) -> str:
    for item in context:
        if question in item["question"]:
            logging.debug(f"Using cached context for question: {question}")
            return item["context"]
        
    entities = extract_main_entity(question)
    if entities:
        context_item = fetch_context(question, entities)
    else:
        context_item = fetch_context(question, [question])

    context.append({"question": question, "context": context_item})
    if len(context) > 10:
        context.pop(0)

    logging.debug(f"fetched and cached new context: {context}")
    return context_item

def parse_command(question: str):
    commands = [
        {"keywords": ["set alarm", "create alarm", "set an alarm", "create an alarm"], "action": "create_alarm"},
        {"keywords": ["delete alarm", "remove alarm", "delete the alarm", "remove the alarm"], "action": "delete_alarm"},
    ]

    for command in commands:
        if any(keyword in question.lower() for keyword in command["keywords"]):
            return command["action"]
    return None


@app.post("/transcribe/")
async def transcribe_audio(file: UploadFile):
    file_path = temp_dir / file.filename
    wav_path = temp_dir / f"{file.filename}.wav"

    with open(file_path, "wb") as f:
        f.write(await file.read())

    try:
        logging.debug(f"file saved to {file_path}")

        try:
            ffmpeg.input(str(file_path)).output(str(wav_path), format="wav", ac=1, ar=16000, af="volume=1.5,dynaudnorm").run(overwrite_output=True)
            logging.debug("converted to .wav")
        except ffmpeg.Error as convert_err:
            logging.error("error in conversion")
            raise ValueError("failed to convert audio file")

        try:
            waveform, sr = torchaudio.load(str(wav_path))
            logging.debug("audio file read")

            if sr != 16000:
                logging.warning("resampling audio to 16khz")
                resampler = torchaudio.transforms.Resample(sr, 16000)
                waveform = resampler(waveform)
        except Exception as wav_err:
            logging.debug("error reading file")
            raise ValueError("failed to upload file")

        try:
            input_features = stt_processor(waveform.numpy(), sampling_rate=16000, return_tensors="pt").input_features
        except Exception as process_err:
            logging.error("error during processing")
        
        try:
            with torch.no_grad():
                predicted_ids = stt_model.generate(input_features, forced_decoder_ids = stt_processor.get_decoder_prompt_ids(language="en", task="transcribe"), temperature=0.1)
                transcription = stt_processor.batch_decode(predicted_ids, skip_special_tokens=True)
                if isinstance(transcription, list) and len(transcription) > 0:
                    transcription = transcription[0].strip()
            return { "transcription": transcription.strip()}
        except Exception as model_error:
            logging.error("error in stt model")
            raise ValueError("failed to transcribe")
    except Exception as e:
        logging.error(f"error during transcription")
        return {"error": str(e)}
    finally:
        if file_path.exists():
            file_path.unlink()
        if wav_path.exists():
            wav_path.unlink()

@app.post("/generate/")
async def generate_response(request: GenerateReq):
    try:
        print("recieved prompt: ", request.prompt)
        response = textgen_model(request.prompt, max_length=300, num_return_sequences=1, temperature=0.7, top_p=0.9, top_k=50)
        print("generated response: ", response[0]["generated_text"])
        return {"response": response[0]["generated_text"]}
    except Exception as e:
        return {"error": str(e)}

@app.post("/qa/")
async def question_answering(request: QA, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    question = request.question.strip().lower()
    args = TTSettings(num_beams=5, min_length=100, max_length=512)
    labels = ["Person", "Location", "Object", "Event", "Other"]
    
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    
    command = parse_command(question)
    if not question:
        return "question is required"
    
    try:
        if command == "create_alarm":
            parsed_time, label = None, "Alarm"

            time_part = re.search(r'\b(\d{1,2}[.:]\d{2}\s?[APap][Mm])\b', question, re.IGNORECASE)
            if time_part:
                time_str = time_part.group(1)
                try:
                    normalized_time = time_str.replace(".", ":").lower().replace(" ", "")
                    parsed_time = datetime.strptime(normalized_time, "%I:%M%p").strftime("%H:%M")
                except ValueError:
                    return {"error": "could not parse time. use format 'HH:MM AM/PM"}
                
            label_match = re.search(r'called\s+"?([^"]+)"?', question, re.IGNORECASE)
            if label_match:
                label = label_match.group(1).strip()

            db_alarm = Alarm(time=parsed_time, label = label, user_id = user.id)
            db.add(db_alarm)
            db.commit()
            db.refresh(db_alarm)
            return{"message": f"alarm set for {parsed_time} called {label}"}
        
        classification = classify_model(question, labels)
        best_case = classification["labels"][0]
        print("\n\n" , best_case, "\n\n")
        if best_case == ["Person", "Location", "Orgaanization"]:
            main_ent = extract_main_entity(question)
            if main_ent:
                question = " ".join(main_ent)

        print("\n\n" , question, "\n\n")
        context_item = get_context(question)

        if best_case == "Person":
            prompt = f"Here is some information: {context_item}\n\nBased on this, Provide an in-depth and detailed conversational answer about this person.\nQuestion: {question}\nAnswer:"
        elif best_case == "Location":
            prompt = f"Here is some information: {context_item}\n\nBased on this, Provide an in-depth and detailed conversational answer about this location.\nQuestion: {question}\nAnswer:"
        elif best_case == "Object":
            prompt = f"Here is some information: {context_item}\n\nBased on this, Provide an in-depth and detailed conversational answer about this object.\nQuestion: {question}\nAnswer:"
        elif best_case == "Event":
            prompt = f"Here is some information: {context_item}\n\nBased on this, Provide an in-depth and detailed conversational answer about this event.\nQuestion: {question}\nAnswer:"
        else:
            prompt = f"Here is some information: {context_item}\n\nBased on this, how would you answer this in a conversational way?\nQuestion: {question}\nAnswer:"
        
        inputs = tokenizer(prompt, return_tensors="pt").to("cuda")
        output = textgen_model(**inputs, max_length=600, min_length=100, num_return_sequences=1, temperature=0.5, top_k=25, top_p=0.9, truncation=True, early_stopping=False)
        result = tokenizer.decode(output[0], skip_special_tokens=True)
        corrected = grammer_model.generate_text(f"grammer:\n{result}", args=args)
        if "Answer:" in corrected.text:
            answer = corrected.text.split('Answer:')[-1].strip()
        else:
            answer = corrected.text.strip()
        print(f"Answer: {answer}")
        return {"answer": answer, "context_used": context}
    except Exception as e:
        return {"error": str(e)}

app.mount('/', socket_app)
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import llm
from app.auth import CurrentUser, get_current_user
from app.config import settings
from app.db import engine
from app.routes import about, admin, assistant, google, wake
from app.voice import VOICES, speech_to_text, text_to_speech

app = FastAPI(title=f"{settings.app_name} API")
app.include_router(assistant.router)
app.include_router(google.router)
app.include_router(admin.router)
app.include_router(about.router)
app.include_router(wake.router)

STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")  # logo, favicon

# The React app (marco/frontend). "npm run build" puts it in frontend/dist and this
# server shows it. Before the first build, the old HTML pages in static/ are shown.
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/assets", StaticFiles(directory=FRONTEND / "assets", check_dir=False), name="assets")


def page_file(old_page: str) -> Path:
    built = FRONTEND / "index.html"
    return built if built.exists() else STATIC / old_page


# ---------------------------------------------------------------- Pages


@app.get("/", include_in_schema=False)
def page():
    """Marco: login, chat, microphone."""
    return FileResponse(page_file("index.html"))


@app.get("/admin", include_in_schema=False)
def admin_page():
    """Admin: users, request times, CSV export. The API checks the role."""
    return FileResponse(page_file("admin.html"))


@app.get("/tools", include_in_schema=False)
def tools_page():
    """The earlier test page: speech -> text and text -> speech."""
    return FileResponse(STATIC / "tools.html")


@app.get("/api/config")
def public_config():
    """Settings the browser needs. Only public values here (anon key is public)."""
    return {
        "supabase_url": settings.supabase_url,
        "supabase_anon_key": settings.supabase_anon_key,
        "google_login": settings.google_login,
        "stt_provider": settings.stt_provider,
        "llm_model": llm.model_name(),  # Gemma 4, see app/llm.py
    }


# ---------------------------------------------------------------- Checks


@app.get("/hello/{name}")
def say_hello(name: str):
    return {"message": f"Сайн уу, {name}! Би Марко."}


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT now() AS db_time, version() AS pg_version")
            ).one()
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"Database error: {error}")

    return {
        "status": "ok",
        "database": "connected",
        "db_time": row.db_time,
        "postgres": row.pg_version,
    }


# ---------------------------------------------------------------- Voice test tools


@app.post("/stt")
async def stt(audio: UploadFile):
    """Upload a recording, get the text back."""
    try:
        user_text = await speech_to_text(await audio.read())
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Яриа таних алдаа: {error}")
    return {"text": user_text}


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    voice: str = "mn-MN-BataaNeural"  # a key of app.voice.VOICES
    rate: int = Field(default=0, ge=-50, le=50)


@app.post("/tts")
async def tts(request: TTSRequest, user: CurrentUser = Depends(get_current_user)):
    """Send text, get speech back (the voice preview in Тохиргоо). Login needed: Chimege costs money."""
    if request.voice not in VOICES:
        raise HTTPException(status_code=422, detail="Ийм хоолой байхгүй")
    if request.voice.startswith("chimege:"):
        # No quiet fallback here: the preview should show if the Chimege voice does not work
        from app import chimege

        try:
            audio = await chimege.synthesize(request.text, request.voice.removeprefix("chimege:"), 1 + request.rate / 100)
        except Exception as error:
            raise HTTPException(status_code=502, detail=f"Чимэгэ дуу үүсгэх алдаа: {error}")
        return Response(content=audio, media_type="audio/wav")
    try:
        audio, audio_type = await text_to_speech(request.text, request.voice, request.rate)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Дуу үүсгэх алдаа: {error}")
    return Response(content=audio, media_type=audio_type)

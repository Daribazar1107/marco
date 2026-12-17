"""POST /api/wake   a short recording -> did the user say the wake word («Марко»)?

Uses the same speech-to-text as everything else (STT_PROVIDER: Chimege or local Whisper).
Not saved in request_logs: most of these pieces are not meant for Marco.
"""

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile

from app.auth import CurrentUser, get_current_user
from app.wake import DEFAULT_WORDS, check

router = APIRouter(prefix="/api", tags=["wake"])

MAX_BYTES = 1024 * 1024  # 8 s of 16 kHz WAV is ~256 KB


@router.post("/wake")
async def wake(
    audio: UploadFile,
    words: str = Form(default=""),  # "Марко" or "Марко, Марк": what the user set in Тохиргоо
    _: CurrentUser = Depends(get_current_user),
):
    data = await audio.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Бичлэг хэт урт байна")
    wake_words = [w.strip()[:30] for w in words.split(",") if w.strip()][:5] or DEFAULT_WORDS
    try:
        return await check(data, wake_words)
    except ImportError:
        raise HTTPException(503, "Дуудах үг локал Whisper шаарддаг (torch, transformers суулгана уу)")
    except Exception as error:
        raise HTTPException(502, f"Дуудах үг шалгах алдаа: {error}")

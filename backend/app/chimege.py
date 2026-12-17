"""Chimege speech-to-text and text-to-speech (cloud API, Mongolian company).

Turn it on in .env:
    STT_PROVIDER=chimege
    CHIMEGE_TOKEN=...            (console.chimege.com)
The voice is picked in Тохиргоо ("chimege:..." voices), see app/voice.py.

API manual: https://docs.api.chimege.com/v1.2/en/
    POST /transcribe     headers: Token, Punctuate: true      body: 16 kHz mono WAV -> text
    POST /synthesize     headers: Token, voice-id, speed      body: text -> WAV (audio/x-wav)
    POST /normalize-text body: text -> numbers and abbreviations written out in words
"""

import asyncio
import io
import wave

import httpx
import numpy as np

from app.config import settings


def to_wav(samples: np.ndarray, rate: int = 16000) -> bytes:
    """Float samples (-1..1) -> 16-bit mono WAV, the format most speech APIs accept."""
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def _read_text(response: httpx.Response) -> str:
    """Chimege may answer with plain text or JSON; take the text either way."""
    if "json" in response.headers.get("content-type", ""):
        data = response.json()
        if isinstance(data, dict):
            for key in ("text", "transcription", "result", "data"):
                if isinstance(data.get(key), str):
                    return data[key]
        return str(data)
    return response.text


TTS_MAX_CHARS = 200  # Chimege counts (and limits) text to speech in 200-character pieces


def split_text(text: str, limit: int = TTS_MAX_CHARS) -> list[str]:
    """Cut a long answer at sentence ends (then commas, then spaces) so each piece fits."""
    pieces, rest = [], text.strip()
    while len(rest) > limit:
        cut = max(rest.rfind(mark, 0, limit) for mark in (". ", "? ", "! "))
        if cut <= 0:
            cut = rest.rfind(", ", 0, limit)
        if cut <= 0:
            cut = rest.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit - 1
        pieces.append(rest[: cut + 1].strip())
        rest = rest[cut + 1 :].strip()
    if rest:
        pieces.append(rest)
    return pieces


def join_wav(parts: list[bytes]) -> bytes:
    """Several WAV files with the same format -> one WAV file."""
    if len(parts) == 1:
        return parts[0]
    frames, params = [], None
    for part in parts:
        with wave.open(io.BytesIO(part)) as wav:
            params = params or wav.getparams()
            frames.append(wav.readframes(wav.getnframes()))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams(params)
        wav.writeframes(b"".join(frames))
    return buffer.getvalue()


async def synthesize(text: str, voice_id: str = "FEMALE3v2", speed: float = 1.0) -> bytes:
    """Text -> WAV with a Chimege voice (voice_id: MALE1v2, FEMALE3v2, ...)."""
    token = settings.chimege_tts_token or settings.chimege_token
    if not token:
        raise RuntimeError("CHIMEGE_TOKEN-ийг .env файлд тохируулна уу")
    auth = {settings.chimege_token_header: token}

    async with httpx.AsyncClient(timeout=30) as client:
        if any(ch.isdigit() for ch in text):
            # "15:00", "2026-11-24" -> words, otherwise the voice skips or misreads them
            normalize_url = settings.chimege_tts_url.rsplit("/", 1)[0] + "/normalize-text"
            try:
                response = await client.post(
                    normalize_url, headers={**auth, "Content-Type": "text/plain"}, content=text.encode("utf-8")
                )
                if response.status_code == 200 and response.text.strip():
                    text = response.text.strip()
            except httpx.HTTPError:
                pass  # read the original text then

        headers = {**auth, "Content-Type": "plain/text", "voice-id": voice_id, "speed": f"{speed:.2f}"}
        responses = await asyncio.gather(
            *(client.post(settings.chimege_tts_url, headers=headers, content=piece.encode("utf-8"))
              for piece in split_text(text))
        )

    parts = []
    for response in responses:
        if response.status_code != 200 or not response.content.startswith(b"RIFF"):
            raise RuntimeError(f"Chimege TTS {response.status_code}: {response.text[:200]}")
        parts.append(response.content)
    return join_wav(parts)


async def transcribe(samples: np.ndarray) -> str:
    if not settings.chimege_token:
        raise RuntimeError("CHIMEGE_TOKEN-ийг .env файлд тохируулна уу")

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            settings.chimege_stt_url,
            headers={
                settings.chimege_token_header: settings.chimege_token,
                "Content-Type": "application/octet-stream",
                "Punctuate": "true",  # adds commas and full stops
            },
            content=to_wav(samples),
        )
    if response.status_code != 200:
        raise RuntimeError(f"Chimege {response.status_code}: {response.text[:200]}")
    return _read_text(response).strip()

"""The assistant API used by the web page.

POST /api/voice    recording -> text -> agent -> voice
POST /api/chat     typed text -> agent -> voice
POST /api/confirm  "Тийм" / "Үгүй" on the confirm card
Every request also saves its timing (app/metrics.py) for the admin page.
GET  /api/conversations        sidebar list
GET  /api/conversations/{id}   one conversation's messages
DELETE /api/conversations/{id}
DELETE /api/conversations      all of them (Тохиргоо page)
"""

import asyncio
import base64
import time

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import conversations, llm
from app.agent import run_agent, run_pending
from app.auth import CurrentUser, get_current_user
from app.config import settings
from app.metrics import Timing, measure, since
from app.voice import VOICES, speech_to_text, text_to_speech

router = APIRouter(prefix="/api", tags=["assistant"])

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # ~ a few minutes; the page stops at 15 s anyway


def pick_voice(voice: str | None) -> str:
    return voice if voice in VOICES else settings.tts_voice


async def speak(text: str, timing: Timing, voice: str | None = None) -> str | None:
    """Marco's answer as base64 audio (mp3 or wav). Text still works if the voice fails."""
    started = time.perf_counter()
    try:
        audio, _ = await text_to_speech(text, pick_voice(voice))
        return base64.b64encode(audio).decode()
    except Exception:
        return None
    finally:
        timing.tts_ms = since(started)


async def answer(
    user: CurrentUser, conversation_id: int | None, user_text: str, timing: Timing, voice: str | None = None
) -> dict:
    conversation_id = conversations.get_or_create(user.id, conversation_id)
    timing.user_text = user_text

    if not user_text:
        reply = "Уучлаарай, би сонссонгүй. Дахин хэлээд үзээрэй."
        return {
            "conversation_id": conversation_id,
            "user_text": "",
            "reply_text": reply,
            "steps": [],
            "pending_action": None,
            "audio_base64": await speak(reply, timing, voice),
        }

    past = conversations.history(conversation_id)
    conversations.save(conversation_id, "user", user_text)
    try:
        result = await asyncio.to_thread(run_agent, user.id, user_text, past)
    except Exception as error:
        raise HTTPException(
            503,
            f"AI загвартай холбогдож чадсангүй ({llm.model_name()}). "
            "'ollama serve' ажиллаж байгаа эсэхийг шалгана уу. "
            f"({error})",
        )
    conversations.save(conversation_id, "assistant", result.reply)
    timing.llm_ms, timing.tool_ms = result.llm_ms, result.tool_ms
    timing.tools = [step["tool"] for step in result.steps]
    failed = [step["result"] for step in result.steps if step["status"] == "error"]
    if failed:  # the answer still goes back, but the admin page counts it as an error
        timing.error = failed[0]

    pending = None
    if result.pending:
        pending = {"id": result.pending.id, "tool": result.pending.tool, "summary": result.pending.summary, "args": result.pending.args}

    return {
        "conversation_id": conversation_id,
        "user_text": user_text,
        "reply_text": result.reply,
        "steps": result.steps,
        "pending_action": pending,
        "audio_base64": await speak(result.reply, timing, voice),
    }


@router.post("/voice")
async def voice(
    audio: UploadFile,
    conversation_id: int | None = Form(default=None),
    voice: str | None = Form(default=None),
    user: CurrentUser = Depends(get_current_user),
):
    with measure(user.id, "voice") as timing:
        data = await audio.read()
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Бичлэг хэт урт байна")
        started = time.perf_counter()
        try:
            user_text = await speech_to_text(data)
        except Exception as error:
            raise HTTPException(502, f"Яриа таних алдаа ({settings.stt_provider}): {error}")
        finally:
            timing.stt_ms = since(started)
        return await answer(user, conversation_id, user_text, timing, voice)


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    conversation_id: int | None = None
    voice: str | None = None


@router.post("/chat")
async def chat(request: ChatRequest, user: CurrentUser = Depends(get_current_user)):
    with measure(user.id, "chat") as timing:
        return await answer(user, request.conversation_id, request.text.strip(), timing, request.voice)


class ConfirmRequest(BaseModel):
    action_id: str
    approve: bool
    conversation_id: int | None = None
    voice: str | None = None


@router.post("/confirm")
async def confirm(request: ConfirmRequest, user: CurrentUser = Depends(get_current_user)):
    with measure(user.id, "confirm") as timing:
        timing.user_text = "Тийм" if request.approve else "Үгүй"
        started = time.perf_counter()
        reply, tool = await asyncio.to_thread(run_pending, user.id, request.action_id, request.approve)
        if tool:
            timing.tools, timing.tool_ms = [tool], since(started)
            if reply.startswith(("Алдаа", "Буруу", "Google бүртгэл")):
                timing.error = reply
        if request.conversation_id:
            conversation_id = conversations.get_or_create(user.id, request.conversation_id)
            conversations.save(conversation_id, "assistant", reply)
        return {"reply_text": reply, "audio_base64": await speak(reply, timing, request.voice)}


# ---------------------------------------------------------------- History (sidebar)


@router.get("/conversations")
def list_conversations(user: CurrentUser = Depends(get_current_user)):
    return conversations.list_for_user(user.id)


@router.delete("/conversations")
def delete_all_conversations(user: CurrentUser = Depends(get_current_user)):
    return {"deleted": conversations.remove_all(user.id)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, user: CurrentUser = Depends(get_current_user)):
    found = conversations.messages(user.id, conversation_id)
    if found is None:
        raise HTTPException(404, "Яриа олдсонгүй")
    return {"id": conversation_id, "messages": found}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, user: CurrentUser = Depends(get_current_user)):
    if not conversations.remove(user.id, conversation_id):
        raise HTTPException(404, "Яриа олдсонгүй")
    return {"deleted": conversation_id}


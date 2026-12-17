"""Wake word: does this short recording start with «Марко»?

The web page listens all the time (when the user turns it on in Тохиргоо). Each time
someone speaks, it sends that short piece here. We turn it into text with the same
speech-to-text as everything else (STT_PROVIDER in .env: Chimege or the local Whisper)
and look for the wake word at the start:

    «Марко»                          -> wake, no command  (the page starts recording)
    «Марко, маргааш юу байгаа вэ?»   -> wake + command    (the page sends the command)
    «өнөөдөр хүйтэн байна»           -> not for Marco     (ignored)

Whisper does not always write the name the same way («Марко», «Марка», «Марк»),
so we compare words by how similar they are, not only exact matches.

With a trained «Hey Marco» model (marco/wakeword/hey_marco.npz, see app/wakeword.py)
the check runs on this Mac instead, in a few milliseconds and for free:

    «Hey Marco»                      -> wake, no command    (no speech-to-text at all)
    «Hey Marco, маргааш юу байгаа?»  -> wake + command      (speech-to-text for the command)
    anything else                    -> not for Marco       (no speech-to-text at all)
"""

import asyncio
import logging
import re
import time
from difflib import SequenceMatcher

import numpy as np

from app import wakeword
from app.config import settings
from app.voice import load_audio, prepare, trim_silence, whisper_transcribe

log = logging.getLogger("uvicorn.error")

DEFAULT_WORDS = ["Марко"]
STRIP_WORDS = ["Хэй Марко", "Эй Марко", "Hey Marco", "Марко"]  # removed from the front of a command
SIMILAR_ENOUGH = 0.75  # 1.0 = exactly the same word
PUNCTUATION = " ,.!?;:-—–…\"'«»()"


# Latin -> Cyrillic, so "Marco" typed in Тохиргоо matches «Марко» written by Chimege
LATIN = [("kh", "х"), ("ch", "ч"), ("sh", "ш"), ("ts", "ц"), ("ya", "я"), ("yu", "ю"), ("ey", "эй"),
         ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("e", "э"), ("f", "ф"), ("g", "г"), ("h", "х"),
         ("i", "и"), ("j", "ж"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"),
         ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"), ("w", "в"), ("x", "кс"),
         ("y", "й"), ("z", "з")]


def normalize(word: str) -> str:
    """Lower case, no punctuation, ё = е, Latin letters -> Cyrillic."""
    text = re.sub(r"[^\w]", "", word.lower()).replace("ё", "е")
    for latin, cyrillic in LATIN:
        text = text.replace(latin, cyrillic)
    return text


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _match_at(clean: list[str], at: int, words: list[str]) -> int:
    """How many words of a wake word start at position at (0 = none)."""
    for word in words:
        wake = [normalize(w) for w in word.split() if normalize(w)]
        if not wake:
            continue
        heard = " ".join(clean[at : at + len(wake)])
        target = " ".join(wake)
        # «Маркотой» (about Marco) is not calling him: the word may not be much longer
        if abs(len(heard) - len(target)) <= 2 and similarity(heard, target) >= SIMILAR_ENOUGH:
            return len(wake)
    return 0


def find_wake_word(text: str, words: list[str]) -> tuple[bool, str]:
    """(wake word found?, the command after it).
    The wake word may be the 1st or 2nd word («Хөөе Марко, ...»).
    Wake words right after it are skipped too: with "Hey, Marco", «Хэй Марко» has no command."""
    spoken = text.split()
    clean = [normalize(w) for w in spoken]
    for start in range(min(2, len(spoken))):
        length = _match_at(clean, start, words)
        if not length:
            continue
        at = start + length
        while at < len(spoken) and (more := _match_at(clean, at, words)):
            at += more
        return True, " ".join(spoken[at:]).strip(PUNCTUATION)
    return False, ""


async def transcribe(samples: np.ndarray) -> str:
    if settings.stt_provider == "chimege":
        from app import chimege

        return await chimege.transcribe(samples)
    # 1 beam: fast enough for a short phrase
    return await asyncio.to_thread(whisper_transcribe, samples, 1)


async def check_by_text(audio: bytes, words: list[str]) -> dict:
    """No trained model: speech-to-text on every piece, then look for the wake word."""
    samples = await asyncio.to_thread(prepare, audio)
    if samples is None:
        return {"text": "", "wake": False, "command": ""}
    text = await transcribe(samples)
    wake, command = find_wake_word(text, words or DEFAULT_WORDS)
    return {"text": text, "wake": wake, "command": command}


_model_broken = False


def detector() -> wakeword.Detector | None:
    """The trained «Hey Marco» model, or None (no model yet, or it can't load)."""
    global _model_broken
    if _model_broken:
        return None
    try:
        return wakeword.get_detector(settings.wake_model, settings.wake_threshold)
    except Exception as error:
        _model_broken = True
        log.warning("«Hey Marco» model did not load, using speech-to-text instead: %s", error)
        return None


def has_speech_after(samples: np.ndarray, end: float, seconds: float = 0.35) -> bool:
    """Did the user keep talking after «Hey Marco» (a command), or is it only the quiet tail?"""
    frame = wakeword.RATE * 3 // 100  # 30 ms
    n = len(samples) // frame
    if n == 0:
        return False
    level = np.sqrt((samples[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    loud = level > max(level.max() * 0.2, 0.003)
    first = int((end + 0.15) * wakeword.RATE) // frame
    return loud[first:].sum() * 0.03 >= seconds


def save_clip(samples: np.ndarray, woke: bool, score: float) -> None:
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{'hey' if woke else 'not'}-{score:.2f}.wav"
    try:
        wakeword.write_wav(wakeword.ROOT / "data" / "live" / name, samples)
    except OSError as error:
        log.warning("could not save wake clip: %s", error)


async def check(audio: bytes, words: list[str]) -> dict:
    model = detector()
    if model is None:
        return await check_by_text(audio, words)

    samples = await asyncio.to_thread(load_audio, audio)
    if len(samples) < wakeword.RATE // 10:
        return {"text": "", "wake": False, "command": ""}
    score, end = await asyncio.to_thread(model.detect, samples)
    if settings.wake_save_clips:
        save_clip(samples, end is not None, score)
    result = {"text": "", "wake": end is not None, "command": "",
              "score": round(score, 3)}
    if end is None or not has_speech_after(samples, end):
        return result  # not for Marco, or «Hey Marco» alone (the page starts recording)

    # «Hey Marco, маргааш юу байгаа вэ?» in one breath: the command is in this piece too
    spoken = trim_silence(samples)
    text = await transcribe(spoken / np.abs(spoken).max() * 0.9)
    found, command = find_wake_word(text, (words or []) + STRIP_WORDS)
    if not found:
        command = text.strip(PUNCTUATION)
    result.update(text=text, command=command)
    return result

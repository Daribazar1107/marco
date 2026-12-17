"""Try the trained «Hey Marco» model.

    python wakeword/test.py                     # listen to the microphone, show the score live
    python wakeword/test.py some.wav folder/    # score files (e.g. data/live/ saved by the server)
"""

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app.wakeword import MODEL_PATH, RATE, Detector, read_audio  # noqa: E402

AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".webm"}


def files(paths: list[str]) -> None:
    detector = Detector()
    found = []
    for arg in paths:
        path = Path(arg)
        found += sorted(p for p in path.rglob("*") if p.suffix.lower() in AUDIO) if path.is_dir() else [path]
    woke = 0
    for path in found:
        score, end = detector.detect(read_audio(path))
        woke += end is not None
        mark = f"СЭРЛЭЭ ({end:.2f} с-д)" if end is not None else ""
        print(f"{score:5.2f}  {'█' * int(score * 20):20s}  {path.name}  {mark}")
    print(f"\n{len(found)} файлаас {woke} нь сэрээсэн (босго {detector.threshold:.2f})")


def microphone() -> None:
    import sounddevice as sd

    from record import resample

    detector = Detector()
    buffer = np.zeros(int(RATE * 2.2), np.float32)  # the last ~2 s: exactly one window
    rate = RATE
    try:
        sd.check_input_settings(samplerate=RATE, channels=1, dtype="float32")
    except Exception:  # this microphone can't do 16 kHz: take its own rate and convert
        rate = int(sd.query_devices(kind="input")["default_samplerate"])

    def heard(indata, frames, at, status):
        nonlocal buffer
        block = resample(indata[:, 0], rate)
        buffer = np.concatenate([buffer[len(block) :], block])

    print(f"«Hey Marco» гэж хэлээд үзээрэй (босго {detector.threshold:.2f}). Ctrl+C = гарах\n")
    quiet_until = 0.0
    with sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=rate // 12, callback=heard):
        try:
            while True:
                time.sleep(0.08)
                scores, _ = detector.scores(buffer.copy(), pad=False)
                score = float(scores[-1]) if len(scores) else 0.0
                if score >= detector.threshold and time.time() > quiet_until:
                    print(f"\r{'':60s}\r>>> HEY MARCO!  {score:.2f}")
                    quiet_until = time.time() + 1.5
                else:
                    print(f"\r{score:4.2f} {'█' * int(score * 40):40s}", end="", flush=True)
        except KeyboardInterrupt:
            print()


if __name__ == "__main__":
    if not MODEL_PATH.exists():
        sys.exit("Загвар алга. Эхлээд: python wakeword/train.py")
    if len(sys.argv) > 1:
        files(sys.argv[1:])
    else:
        microphone()

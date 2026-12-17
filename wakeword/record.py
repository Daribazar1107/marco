"""Record your own voice to train «Hey Marco».

    python wakeword/record.py hey          # 50 x «Hey Marco»               -> data/hey/
    python wakeword/record.py similar      # words that sound close but are not it -> data/similar/
    python wakeword/record.py talk 10      # 10 minutes of normal sound   -> data/talk/
    python wakeword/record.py others 20    # another person's «Hey Marco» -> data/others/ (test only)

Run from the marco folder with the backend's venv on (needs: pip install sounddevice).
macOS asks once to let Terminal use the microphone: allow it.
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app.wakeword import RATE, write_wav  # noqa: E402
from train import take_problem  # noqa: E402

DATA = HERE / "data"
TAKE = 3.0  # seconds per «Hey Marco»

# Say it a little differently each time: the model learns your voice, not one recording
HEY_TIPS = [
    "энгийн",
    "чанга",
    "аяархан",
    "хурдан",
    "удаан",
    "микрофоноос 1-2 метр холоос",
    "хажуу тийш харж",
    "инээмсэглэж / хөгжилтэй",
    "ядарсан мэт",
    "«Hey… Marco» гэж завсарлаж",
]

# Close to «Hey Marco» but must NOT wake Marco (the «Hey Mar…» ones first: the hardest)
SIMILAR = [
    "Hey Mar",
    "Hey Margareta",
    "Hey Margaret",
    "Hey Marge",
    "Hey Martha",
    "Hey Marty",
    "Hey Marcus",
    "Hey Mars",
    "Hey Maria",
    "Hey Marvin",
    "Хэй Маргад",
    "Хэй Марго",
    "Хэй Ма",
    "Марко",
    "Хэй Марк",
    "Хэй Мария",
    "Марка",
    "Эй найз",
    "Hey Mark",
    "Hey Mike",
    "Hey Mario",
    "Hey Google",
    "Маргааш",
    "Хэй хэй",
    "Марал",
    "Монгол",
    "Market",
    "Hey, how are you?",
    "Мах авчраарай",
]


def record(seconds: float) -> np.ndarray:
    """Record from the default microphone -> 16 kHz mono, -1..1."""
    import sounddevice as sd

    try:
        audio = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="float32")
        sd.wait()
        return audio[:, 0]
    except Exception:
        # some microphones can't do 16 kHz: record at their own rate and convert
        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        audio = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="float32")
        sd.wait()
        return resample(audio[:, 0], rate)


def resample(samples: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE:
        return samples
    k = max(1, round(rate / RATE))  # simple low-pass so high sounds don't fold down
    smooth = np.convolve(samples, np.ones(k) / k, mode="same")
    t_new = np.arange(int(len(samples) * RATE / rate)) / RATE
    return np.interp(t_new, np.arange(len(samples)) / rate, smooth).astype(np.float32)


def next_path(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    numbers = [int(p.stem) for p in folder.glob("*.wav") if p.stem.isdigit()]
    return folder / f"{max(numbers, default=0) + 1:04d}.wav"


def check(samples: np.ndarray, whole_word: bool) -> str:
    """Empty = good. Otherwise what's wrong with the take."""
    peak = float(np.abs(samples).max())
    if peak < 0.02:
        return "Дуу бараг сонсогдсонгүй (микрофон, зөвшөөрлөө шалгана уу)"
    if peak > 0.99:
        return "Хэт чанга, дуу тасарсан байна. Бага зэрэг хол/аяархан"
    if whole_word and (problem := take_problem(samples)):
        return problem[0].upper() + problem[1:]  # «Hey Marco» must be whole: Enter, then speak
    return ""


def takes(folder: Path, prompts: list[str], count: int, whole_word: bool = False) -> None:
    saved: list[Path] = []
    print("Enter = бичих · r + Enter = сүүлийнхийг устгах · q + Enter = дуусгах\n")
    while len(saved) < count:
        prompt = prompts[len(saved) % len(prompts)]
        answer = input(f"[{len(saved) + 1}/{count}] {prompt}  > ").strip().lower()
        if answer == "q":
            break
        if answer == "r":
            if saved:
                saved.pop().unlink(missing_ok=True)
                print("  устгалаа")
            continue
        print("  ● ЯРЬ...", end="", flush=True)
        samples = record(TAKE)
        problem = check(samples, whole_word)
        if problem:
            print(f"\r  ✗ {problem}. Дахиад.")
            continue
        path = next_path(folder)
        write_wav(path, samples)
        saved.append(path)
        print(f"\r  ✓ {path.relative_to(HERE)}")
    print(f"\n{len(saved)} бичлэг хадгаллаа. Нийт {len(list(folder.glob('*.wav')))} → {folder.relative_to(HERE)}/")


def talk(minutes: int) -> None:
    folder = DATA / "talk"
    folder.mkdir(parents=True, exist_ok=True)
    print(
        "Энгийнээр ярь, ном чанга унш, утсаар ярь, YouTube / хөгжим / ТВ тоглуул, гараар бич...\n"
        "Гол нь «Hey Marco» гэж БҮҮ хэл. Энэ бол Марко сэрэх ёсгүй дуу.\n"
        "Ctrl+C = зогсоох (бичсэн минутууд хадгалагдана)\n"
    )
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        for minute in range(minutes):
            print(f"  ● {minute + 1}/{minutes} минут...", flush=True)
            samples = record(60)
            write_wav(folder / f"{stamp}-{minute + 1:02d}.wav", samples)
    except KeyboardInterrupt:
        print("\nЗогслоо.")
    total = sum(p.stat().st_size for p in folder.glob("*.wav")) / (RATE * 2 * 60)
    print(f"data/talk/ дотор нийт ~{total:.0f} минут байна (10-аас дээш байвал сайн).")


def main():
    parser = argparse.ArgumentParser(description="«Hey Marco» сургах бичлэг")
    parser.add_argument("what", choices=["hey", "similar", "talk", "others"])
    parser.add_argument("count", nargs="?", type=int, help="hey/similar: хэдэн бичлэг, talk: хэдэн минут")
    args = parser.parse_args()

    if args.what == "hey":
        print("«Hey Marco» гэж хэлнэ. Зааврын дагуу өөр өөрөөр хэлээрэй.")
        takes(DATA / "hey", [f"«Hey Marco» — {tip}" for tip in HEY_TIPS], args.count or 50, whole_word=True)
    elif args.what == "others":
        print("Өөр хүнээр «Hey Marco» гэж хэлүүлнэ. Эдгээрээр зөвхөн шалгана, сургахгүй.")
        takes(DATA / "others", [f"«Hey Marco» — {tip}" for tip in HEY_TIPS[:6]], args.count or 20, whole_word=True)
    elif args.what == "similar":
        print("Дэлгэц дээр гарсан үгийг хэлнэ. Эдгээрт Марко сэрэх ЁСГҮЙ.")
        prompts = [f"«{word}»" for word in SIMILAR]
        takes(DATA / "similar", prompts, args.count or len(SIMILAR))
    else:
        talk(args.count or 10)


if __name__ == "__main__":
    main()

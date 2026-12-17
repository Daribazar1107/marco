"""Extra training sound made by computer voices (edge-tts, already used by Marco).

    python wakeword/synth.py            # 300 «Hey Marco» + 300 other phrases (~3-5 min, needs internet)
    python wakeword/synth.py --close 300  # only 300 more close-sounding ones («Hey Mar», «Hey Margareta»...)

Many different voices saying «Hey Marco» teach the model the phrase itself, not only
your voice. The other phrases (Mongolian commands, close-sounding words) teach it what
NOT to wake up on. Your own recordings (record.py) still matter most.
"""

import argparse
import asyncio
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app.wakeword import read_audio, write_wav  # noqa: E402

DATA = HERE / "data"

HEY_EN = ["Hey Marco", "Hey, Marco.", "Hey Marco!", "Hey Marco?", "hey marco"]
HEY_MN = ["Хэй Марко", "Хэй, Марко.", "Хэй Марко!"]

# close sounding: the hardest ones (synth.py --close makes only these)
CLOSE = [
    "Hey Mar", "Hey Ma", "Hey Mark", "Hey Marge", "Hey Margaret", "Hey Margareta", "Hey Margo", "Hey Martha",
    "Hey Marty", "Hey Marcus", "Hey Mars", "Hey Maria", "Hey Mario", "Hey Marvin", "Hey Marla", "Hey Marley",
    "Hey Mike", "Hey Google", "Hey there", "Marco", "Market", "Marker",
    "Марко", "Хэй Марк", "Хэй Ма", "Хэй Маргад", "Хэй Марго", "Марка", "Эй найз", "Хэй хэй", "Марал", "Маргааш",
]

NOT_HEY = CLOSE + [
    # what people say to Marco, without the wake word
    "Маргааш арван цагт уулзалт товлооч", "Болдод имэйл бичээд өгөөч", "Өнөөдөр надад ямар ажил байна",
    "Тооны машин нээ", "Цаг агаар ямар байна", "Сарангийн утасны дугаарыг олоод өг",
    "Хуанли дээр юу байгааг хэлээч", "Энэ долоо хоногийн уулзалтуудыг жагсаа",
    # everyday speech
    "Сайн байна уу, юу байна", "Би одоо гэртээ харьж байна", "Хоол идэх үү", "Дараа нь залгая",
    "Энэ ном их сонирхолтой юм", "Өнөөдөр их хүйтэн байна шүү", "Хичээл хэдэн цагт эхлэх вэ",
    "Тийм ээ, тэгье", "Үгүй ээ, хэрэггүй", "Баярлалаа, баяртай",
    "How are you doing today", "I will call you later", "What time is it", "Can you open the door",
    "Let's go to the market", "My name is Mark", "The weather is nice today", "Thank you very much",
]

RATES = ["-20%", "-10%", "+0%", "+10%", "+20%"]
PITCHES = ["-10Hz", "-5Hz", "+0Hz", "+5Hz", "+10Hz"]


async def say(text: str, voice: str, rate: str, pitch: str) -> bytes:
    import edge_tts

    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return bytes(audio)


async def make(jobs: list[tuple[str, str, Path]], parallel: int = 6) -> int:
    limit = asyncio.Semaphore(parallel)
    done = 0

    async def one(text: str, voice: str, path: Path):
        nonlocal done
        async with limit:
            for _ in range(2):  # one retry
                try:
                    mp3 = await say(text, voice, random.choice(RATES), random.choice(PITCHES))
                    tmp = path.with_suffix(".mp3")
                    tmp.write_bytes(mp3)
                    write_wav(path, read_audio(tmp))
                    tmp.unlink()
                    done += 1
                    if done % 25 == 0:
                        print(f"  {done}/{len(jobs)}")
                    return
                except Exception as error:
                    last = error
            print(f"  алгаслаа ({voice}): {last}")

    await asyncio.gather(*(one(*job) for job in jobs))
    return done


async def main_async(count: int, close_only: int = 0):
    import edge_tts

    voices = await edge_tts.list_voices()
    english = [v["ShortName"] for v in voices if v["Locale"].startswith("en-")]
    mongolian = [v["ShortName"] for v in voices if v["Locale"].startswith("mn-")]
    print(f"{len(english)} англи, {len(mongolian)} монгол хоолой олдлоо")

    hey_dir, not_dir = DATA / "synth_hey", DATA / "synth_not"
    hey_dir.mkdir(parents=True, exist_ok=True)
    not_dir.mkdir(parents=True, exist_ok=True)

    def cyrillic(text: str) -> bool:
        return any("а" <= ch.lower() <= "я" or ch in "өүёӨҮЁ" for ch in text)

    jobs = []
    if close_only:  # only more close-sounding negatives, after the files already there
        first = max((int(p.stem) for p in not_dir.glob("*.wav") if p.stem.isdigit()), default=-1) + 1
        for i in range(close_only):
            text = CLOSE[i % len(CLOSE)]
            pool = mongolian if cyrillic(text) and mongolian else english
            jobs.append((text, random.choice(pool), not_dir / f"{first + i:04d}.wav"))
        count = 0
    for i in range(count):
        if mongolian and i % 4 == 0:  # every 4th in a Mongolian voice
            jobs.append((random.choice(HEY_MN), random.choice(mongolian), hey_dir / f"{i:04d}.wav"))
        else:
            jobs.append((random.choice(HEY_EN), random.choice(english), hey_dir / f"{i:04d}.wav"))
    for i in range(count):
        text = NOT_HEY[i % len(NOT_HEY)]
        pool = mongolian if cyrillic(text) and mongolian else english
        jobs.append((text, random.choice(pool), not_dir / f"{i:04d}.wav"))

    print(f"{len(jobs)} бичлэг үүсгэж байна...")
    done = await make(jobs)
    print(f"Боллоо: {done} файл → data/synth_hey/, data/synth_not/")


def main():
    parser = argparse.ArgumentParser(description="edge-tts-ээр сургалтын дуу үүсгэх")
    parser.add_argument("count", nargs="?", type=int, default=300, help="«Hey Marco» хэдэн ширхэг (бусад нь мөн адил)")
    parser.add_argument("--close", type=int, default=0, help="зөвхөн төстэй үгс («Hey Mar»...) нэмэх, хэдэн ширхэг")
    args = parser.parse_args()
    random.seed(time.time() if args.close else 7)
    asyncio.run(main_async(args.count, args.close))


if __name__ == "__main__":
    main()

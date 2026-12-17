"""Train the «Hey Marco» detector, and measure honestly how well it works.

    python wakeword/train.py        # -> wakeword/hey_marco.npz (the model) + wakeword/report.json

Uses everything in wakeword/data/:
    hey/         your «Hey Marco»                      (record.py hey)
    similar/     close words you said                  (record.py similar)
    talk/        normal sound, any length/format       (record.py talk, or drop mp3/m4a/wav here)
    synth_hey/   computer voices «Hey Marco»           (synth.py, optional)
    synth_not/   computer voices, other phrases        (synth.py, optional)
    others/      other people's «Hey Marco»            (optional, ONLY for testing, never trained on)

How it learns:
  1. Each recording is changed a little many times (speed, loudness, background noise),
     so 50 recordings become ~500 different examples.
  2. openWakeWord's models turn the sound into embeddings (app/wakeword.py).
  3. A small neural network (1536 -> 64 -> 1) learns: «Hey Marco» just ended = 1, else 0.
     Half the word («Hey Mar…», made by cutting your recordings) counts as 0 too, and
     takes where the recording cut the word off are left out.

How it is tested (5-fold cross-validation):
  The files are split into 5 groups. 5 networks are trained, each without one group, and
  each is tested on the group it never saw. So every recording is tested exactly once, by
  a network that did not learn from it. Those results pick the threshold and go to
  report.json. Then the final network is trained on everything and saved.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app.wakeword import RATE, Features, Network, read_audio  # noqa: E402

DATA = HERE / "data"
MODEL = HERE / "hey_marco.npz"
REPORT = HERE / "report.json"
AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".webm", ".mp4"}

MAX_FALSE_PER_HOUR = 1.0  # threshold choice: at most this many false wake-ups per hour of talk
MAX_SIMILAR = 0.05  # and at most 5% of close-sounding words


# ---------- data ----------


def load(folder: str) -> list[tuple[str, np.ndarray]]:
    path = DATA / folder
    clips = []
    for file in sorted(path.glob("*")) if path.exists() else []:
        if file.suffix.lower() in AUDIO:
            try:
                samples = read_audio(file)
                if len(samples) > RATE // 4:
                    clips.append((f"{folder}/{file.name}", samples))
            except Exception as error:
                print(f"  уншиж чадсангүй {file.name}: {error}")
    return clips


def speech_span(samples: np.ndarray, gap: float = 0.6) -> tuple[float, float] | None:
    """Where the speech is (start, end in seconds): the loudest part, plus everything loud
    joined to it by pauses shorter than gap («Hey … Marco» stays one piece, a click doesn't)."""
    frame = RATE // 50  # 20 ms
    n = len(samples) // frame
    if n < 5:
        return None
    level = np.sqrt((samples[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    level = np.convolve(level, np.ones(3) / 3, mode="same")
    floor, peak = np.percentile(level, 20), level.max()
    if peak < 3 * floor + 1e-4:
        return None  # nothing stands out from the background
    loud = np.flatnonzero(level > floor + 0.2 * (peak - floor))
    limit = int(gap * 50)
    lo = hi = int(np.searchsorted(loud, int(level.argmax())))
    while lo > 0 and loud[lo] - loud[lo - 1] <= limit:
        lo -= 1
    while hi < len(loud) - 1 and loud[hi + 1] - loud[hi] <= limit:
        hi += 1
    return loud[lo] * frame / RATE, (loud[hi] + 1) * frame / RATE


def take_problem(samples: np.ndarray) -> str:
    """Empty if a «Hey Marco» recording is usable, otherwise what is wrong with it.
    A cut take («Hey Mar…») marked as «Hey Marco» teaches the model to wake on half the word."""
    span = speech_span(samples)
    if span is None:
        return "дуу сонсогдсонгүй"
    start, end = span
    if start < 0.1:
        return "бичлэг эхлэхээс өмнө хэлж эхэлсэн"
    if end > len(samples) / RATE - 0.15:
        return "хэлж дуусаагүй байхад бичлэг дууссан"
    if end - start < 0.3:
        return "хэт богино, үгийн хэсэг л орсон"
    if end - start > 2.0:
        return "хэт урт, өөр дуу орсон"
    return ""


def truncate(samples: np.ndarray, rng: np.random.Generator, share: float | None = None) -> np.ndarray | None:
    """«Hey Mar…»: the same recording cut before «Marco» ends. Must NOT wake Marco."""
    span = speech_span(samples)
    if span is None:
        return None
    start, end = span
    cut = int((start + (share or rng.uniform(0.4, 0.7)) * (end - start)) * RATE)
    x = samples[:cut].copy()
    fade = min(320, len(x))
    x[len(x) - fade :] *= np.linspace(1, 0, fade, dtype=np.float32)  # no click at the cut
    return x


# ---------- changing the sound a little ----------


class Noise:
    """Background sound to mix in: your talk/ recordings + made-up hiss and hum."""

    def __init__(self, clips: list, rng: np.random.Generator):
        made = [rng.normal(0, 1, RATE * 20).astype(np.float32)]  # white hiss
        pink = np.cumsum(rng.normal(0, 1, RATE * 20)).astype(np.float32)
        made.append(pink - np.convolve(pink, np.ones(400) / 400, mode="same"))  # deeper rumble
        t = np.arange(RATE * 20) / RATE
        made.append((np.sin(2 * np.pi * 50 * t) + 0.5 * np.sin(2 * np.pi * 150 * t)).astype(np.float32))  # hum
        self.pool = [c for _, c in clips if len(c) > RATE] + made
        self.rng = rng

    def piece(self, length: int) -> np.ndarray:
        source = self.pool[self.rng.integers(len(self.pool))]
        if len(source) < length:
            source = np.tile(source, length // len(source) + 1)
        start = self.rng.integers(0, len(source) - length + 1)
        return source[start : start + length]


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)) + 1e-9)


def augment(samples: np.ndarray, rng: np.random.Generator, noise: Noise):
    """One changed copy: (sound, (speech start, speech end) in it in seconds, or None)."""
    x = samples.astype(np.float32)
    if rng.random() < 0.6:  # a bit faster / slower (also moves the pitch)
        speed = rng.uniform(0.88, 1.12)
        x = np.interp(np.arange(int(len(x) / speed)) * speed, np.arange(len(x)), x).astype(np.float32)
    x = x / (np.abs(x).max() + 1e-6) * 10 ** (rng.uniform(-30, -1) / 20)  # quiet ... loud
    span = speech_span(x)  # measured before the noise goes in
    before = int(rng.uniform(0.2, 1.0) * RATE)
    after = int(rng.uniform(0.1, 0.8) * RATE)
    out = np.concatenate([np.zeros(before, np.float32), x, np.zeros(after, np.float32)])
    if rng.random() < 0.7:  # background sound, 3 (noisy) ... 25 dB (quiet room)
        bg = noise.piece(len(out))
        bg = bg / rms(bg) * rms(x) / 10 ** (rng.uniform(3, 25) / 20)
        out = out + bg
    if span is not None:
        span = (span[0] + before / RATE, span[1] + before / RATE)
    return np.clip(out, -1, 1), span


# ---------- turning clips into training windows ----------


def positive_windows(clips, copies, features, rng, noise):
    pos, quiet, partial = [], [], []
    for _, samples in clips:
        for _ in range(copies):
            x, span = augment(samples, rng, noise)
            if span is None:
                continue
            start, end = span
            windows, ends = features.windows(x)
            done = (ends >= end - 0.08) & (ends <= end + 0.4)
            before = ends <= start + 0.15
            half = (ends > start + 0.15) & (ends <= end - 0.25)
            pos.append(windows[done])  # 1: «Hey Marco» just ended
            quiet.append(windows[before])  # 0: before it started, only silence / noise
            partial.append(windows[half])  # 0: «Hey Mar…» so far
    return pos, quiet, partial


def truncated_windows(clips, copies, features, rng, noise):
    """Cut recordings («Hey Mar», «Hey Ma») followed by silence: all must be 0."""
    out = []
    for _, samples in clips:
        for _ in range(copies):
            x = truncate(samples, rng)
            if x is not None and len(x) > RATE // 10:
                out.append(features.windows(augment(x, rng, noise)[0])[0])
    return out


def negative_windows(clips, copies, features, rng, noise):
    out = []
    for _, samples in clips:
        for _ in range(copies):
            x, _ = augment(samples, rng, noise)
            out.append(features.windows(x)[0])
    return out


def talk_windows(clips, features, rng):
    """Long sound: every window (like the live microphone), plus random short pieces
    padded with silence (like the pieces the web page sends to /api/wake)."""
    out = []
    for _, samples in clips:
        for start in range(0, max(1, len(samples) - RATE * 3), RATE * 28):
            piece = samples[start : start + RATE * 30] * 10 ** (rng.uniform(-10, 6) / 20)
            out.append(features.windows(np.clip(piece, -1, 1), pad=False)[0])
        for _ in range(int(len(samples) / RATE / 3)):
            length = int(rng.uniform(0.5, 8) * RATE)
            start = rng.integers(0, max(1, len(samples) - length))
            out.append(features.windows(samples[start : start + length])[0])
    return out


def stack(parts: list) -> np.ndarray:
    parts = [p for p in parts if len(p)]
    return np.concatenate(parts).astype(np.float32) if parts else np.zeros((0, 16, 96), np.float32)


# ---------- the network ----------


def train_network(pos, hard, easy, steps, hidden, seed, quiet=False):
    rng = np.random.default_rng(seed)
    sample = np.concatenate([p[rng.integers(len(p), size=min(len(p), 20000))] for p in (pos, hard, easy) if len(p)])
    flat = sample.reshape(len(sample), -1)
    mean, std = flat.mean(0), flat.std(0) + 0.01
    params = {
        "w1": rng.normal(0, math.sqrt(2 / flat.shape[1]), (flat.shape[1], hidden)).astype(np.float32),
        "b1": np.zeros(hidden, np.float32),
        "w2": rng.normal(0, math.sqrt(1 / hidden), (hidden, 1)).astype(np.float32),
        "b2": np.zeros(1, np.float32),
    }
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(p) for k, p in params.items()}
    # each batch: 96 «Hey Marco», 96 close words, 64 other sound (close words are the hard part)
    pools = [(pos, 96, 1.0)]
    if len(hard) and len(easy):
        pools += [(hard, 96, 0.0), (easy, 64, 0.0)]
    else:
        pools += [(hard if len(hard) else easy, 160, 0.0)]

    for step in range(1, steps + 1):
        lr = 1e-3 * 0.5 * (1 + math.cos(math.pi * step / steps))
        xs, ys = [], []
        for pool, size, label in pools:
            xs.append(pool[rng.integers(len(pool), size=size)])
            ys.append(np.full(size, label, np.float32))
        x = (np.concatenate(xs).reshape(-1, mean.size) - mean) / std
        y = np.concatenate(ys)

        pre = x @ params["w1"] + params["b1"]
        keep = (rng.random(pre.shape) > 0.3) / 0.7  # dropout: don't lean on a few numbers
        h = np.maximum(pre, 0) * keep
        p = 1 / (1 + np.exp(-np.clip((h @ params["w2"] + params["b2"])[:, 0], -30, 30)))
        loss = -np.mean(y * np.log(p + 1e-7) + (1 - y) * np.log(1 - p + 1e-7))

        d = ((p - y) / len(y))[:, None]
        dh = (d @ params["w2"].T) * keep * (pre > 0)
        grads = {"w2": h.T @ d, "b2": d.sum(0), "w1": x.T @ dh, "b1": dh.sum(0)}
        for k in params:  # Adam
            g = grads[k] + (1e-4 * params[k] if k.startswith("w") else 0)
            m[k] = 0.9 * m[k] + 0.1 * g
            v[k] = 0.999 * v[k] + 0.001 * g * g
            params[k] -= lr * (m[k] / (1 - 0.9**step)) / (np.sqrt(v[k] / (1 - 0.999**step)) + 1e-8)
        if not quiet and (step % 500 == 0 or step == steps):
            print(f"  алхам {step}/{steps}  алдагдал {loss:.4f}")
    return Network({**params, "mean": mean, "std": std}), {**params, "mean": mean, "std": std}


# ---------- testing on the files kept aside ----------


def false_alarms(scores: np.ndarray, threshold: float) -> int:
    """Times it would wake up: crossing the threshold, at most once per 2 s."""
    count, quiet_until = 0, -1
    for i, s in enumerate(scores):
        if s >= threshold and i >= quiet_until:
            count += 1
            quiet_until = i + 25  # 25 x 80 ms = 2 s
    return count


THRESHOLDS = np.round(np.arange(0.3, 0.96, 0.05), 2)


def prepare(group, clips, copies, features, rng, noise, test_noise):
    """Every file -> its training windows (changed copies) and its test material (as recorded)."""
    items = []
    for name, samples in clips:
        item = {"name": name, "group": group}
        one = [(name, samples)]
        if group in ("hey", "synth_hey"):
            pos, quiet, partial = positive_windows(one, copies, features, rng, noise)
            item["pos"] = stack(pos)
            item["easy"] = stack(quiet)
            item["hard"] = stack(partial + truncated_windows(one, 4 if group == "hey" else 1, features, rng, noise))
            item["test"] = features.windows(samples)[0]
            bg = test_noise.piece(len(samples))
            noisy = np.clip(samples + bg / rms(bg) * rms(samples) / 10 ** (10 / 20), -1, 1)  # 10 dB
            item["test_noisy"] = features.windows(noisy)[0]
            half = truncate(samples, None, share=0.6)  # «Hey Mar…»
            item["test_half"] = features.windows(half)[0] if half is not None else None
        elif group in ("similar", "synth_not"):
            item["hard"] = stack(negative_windows(one, 10 if group == "similar" else 2, features, rng, noise))
            item["test"] = features.windows(samples)[0]
        elif group == "talk":
            item["easy"] = stack(talk_windows(one, features, rng))
            item["test_talk"] = features.windows(samples, pad=False)[0]
            item["seconds"] = len(samples) / RATE
        elif group == "others":  # test only
            item["test"] = features.windows(samples)[0]
            bg = test_noise.piece(len(samples))
            item["test_noisy"] = features.windows(np.clip(samples + bg / rms(bg) * rms(samples) / 10 ** 0.5, -1, 1))[0]
        items.append(item)
    return items


def assign_folds(items, k, rng):
    """Spread each kind of file evenly over the k groups."""
    for group in {it["group"] for it in items}:
        members = [it for it in items if it["group"] == group]
        for rank, i in enumerate(rng.permutation(len(members))):
            members[i]["fold"] = rank % k


def training_set(items):
    def take(key):
        return stack([it[key] for it in items if key in it])

    return take("pos"), take("hard"), take("easy")


class Tally:
    """Counts over thresholds, added up over the folds."""

    def __init__(self):
        self.n = {}

    def add(self, key, scores, threshold_rule=lambda s, t: s >= t):
        row = self.n.setdefault(key, [np.zeros(len(THRESHOLDS)), 0])
        for value in scores:
            row[0] += np.array([threshold_rule(value, t) for t in THRESHOLDS], dtype=float)
            row[1] += 1

    def share(self, key):
        if key not in self.n or not self.n[key][1]:
            return [None] * len(THRESHOLDS)
        hits, total = self.n[key]
        return list(hits / total)


def best_score(network, windows):
    return float(network.scores(windows).max()) if windows is not None and len(windows) else 0.0


def test_fold(network, items, tally, fold_recall):
    talk_alarms, talk_seconds = np.zeros(len(THRESHOLDS)), 0.0
    for it in items:
        g = it["group"]
        if g == "hey":
            tally.add("recall", [best_score(network, it["test"])])
            tally.add("recall_noisy_10db", [best_score(network, it["test_noisy"])])
            if it["test_half"] is not None:
                tally.add("half_word_false", [best_score(network, it["test_half"])])
        elif g == "synth_hey":
            tally.add("synth_recall", [best_score(network, it["test"])])
        elif g == "similar":
            tally.add("own_similar_false", [best_score(network, it["test"])])
            tally.add("similar_false", [best_score(network, it["test"])])
        elif g == "synth_not":
            tally.add("similar_false", [best_score(network, it["test"])])
        elif g == "talk" and len(it["test_talk"]):
            scores = network.scores(it["test_talk"])
            talk_alarms += [false_alarms(scores, t) for t in THRESHOLDS]
            talk_seconds += it["seconds"]
    tally.n.setdefault("talk", [np.zeros(len(THRESHOLDS)), 0.0])
    tally.n["talk"][0] += talk_alarms
    tally.n["talk"][1] += talk_seconds
    own = [best_score(network, it["test"]) for it in items if it["group"] == "hey"]
    if own:
        fold_recall.append([float(np.mean(np.array(own) >= t)) for t in THRESHOLDS])


def make_table(tally, fold_recall):
    alarms, seconds = tally.n.get("talk", [np.zeros(len(THRESHOLDS)), 0.0])
    spread = np.std(np.array(fold_recall), axis=0) if fold_recall else [None] * len(THRESHOLDS)
    table = []
    for i, t in enumerate(THRESHOLDS):
        table.append(
            {
                "threshold": float(t),
                "recall": tally.share("recall")[i],
                "recall_std_over_folds": None if spread[i] is None else float(spread[i]),
                "recall_noisy_10db": tally.share("recall_noisy_10db")[i],
                "synth_voices_recall": tally.share("synth_recall")[i],
                "similar_false": tally.share("similar_false")[i],
                "own_similar_false": tally.share("own_similar_false")[i],
                "half_word_false": tally.share("half_word_false")[i],
                "false_per_hour": float(alarms[i] / (seconds / 3600)) if seconds else None,
            }
        )
    return table, seconds


def pick_threshold(table) -> float:
    ok = [
        r
        for r in table
        if (r["false_per_hour"] is None or r["false_per_hour"] <= MAX_FALSE_PER_HOUR)
        and (r["similar_false"] is None or r["similar_false"] <= MAX_SIMILAR)
        and (r["half_word_false"] is None or r["half_word_false"] <= MAX_SIMILAR)
    ]
    if not ok:
        print("  ! Аль ч босгонд буруу сэрэлт олон байна. Илүү их talk/similar бичлэг нэмээд дахин сургаарай.")
        # the fewest mistakes, then the best recall
        def mistakes(r):
            return (r["false_per_hour"] or 0, (r["similar_false"] or 0) + (r["half_word_false"] or 0))

        fewest = min(mistakes(r) for r in table)
        ok = [r for r in table if mistakes(r) == fewest]
    def found(r):  # hears «Hey Marco» best: in a quiet room first, then with noise
        return (round(r["recall"] or 0, 6), round(r["recall_noisy_10db"] or 0, 6))

    best = max(found(r) for r in ok)
    tied = sorted(r["threshold"] for r in ok if found(r) == best)
    return tied[len(tied) // 2]  # the middle of the equally good ones: room on both sides


def pct(x):
    return "   -  " if x is None else f"{x * 100:5.1f}%"


def main():
    parser = argparse.ArgumentParser(description="«Hey Marco» загвар сургах")
    parser.add_argument("--steps", type=int, default=3000)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--copies", type=int, default=10, help="өөрийн бичлэг бүрээс хэдэн өөрчилсөн хувилбар")
    parser.add_argument("--folds", type=int, default=5, help="хөндлөн шалгалтын бүлгийн тоо")
    parser.add_argument("--threshold", type=float, default=0, help="босгыг өөрөө заах (0 = автоматаар)")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    started = time.time()
    rng = np.random.default_rng(args.seed)

    print("1/4 Бичлэгүүдийг уншиж байна...")
    groups = ("hey", "synth_hey", "similar", "synth_not", "talk", "others")
    data = {name: load(name) for name in groups}
    for name, clips in data.items():
        print(f"  {name:10s} {len(clips):4d} файл, {sum(len(s) for _, s in clips) / RATE / 60:5.1f} мин")
    bad = [(name, why) for name, s in data["hey"] if (why := take_problem(s))]
    if bad:
        print(f"  Сургалтад оруулаагүй {len(bad)} бичлэг (record.py hey-ээр шинээр нэмж болно):")
        for name, why in bad:
            print(f"    {name}: {why}")
        skip = {name for name, _ in bad}
        data["hey"] = [(n, s) for n, s in data["hey"] if n not in skip]
    if len(data["hey"]) + len(data["synth_hey"]) < 20:
        sys.exit("«Hey Marco» бичлэг хэт цөөн байна: python wakeword/record.py hey")
    if not (data["similar"] or data["synth_not"] or data["talk"]):
        sys.exit("Марко сэрэх ёсгүй дуу алга: python wakeword/record.py similar  ба  record.py talk 10")

    print("2/4 Дууг өөрчилж, embedding болгож байна...")
    features = Features()
    noise = Noise(data["talk"], rng)
    test_noise = Noise([], np.random.default_rng(99))  # made-up noise only: no recording is used twice
    items = []
    for name in groups:
        items += prepare(name, data[name], args.copies if name == "hey" else 2, features, rng, noise, test_noise)
    others = [it for it in items if it["group"] == "others"]
    items = [it for it in items if it["group"] != "others"]
    assign_folds(items, args.folds, rng)

    print(f"3/4 Хөндлөн шалгалт: {args.folds} удаа сургаж, сураагүй бүлэг дээр нь шалгана...")
    tally, fold_recall = Tally(), []
    for fold in range(args.folds):
        train_items = [it for it in items if it["fold"] != fold]
        test_items = [it for it in items if it["fold"] == fold]
        network, _ = train_network(*training_set(train_items), args.steps, args.hidden, args.seed + fold, quiet=True)
        test_fold(network, test_items, tally, fold_recall)
        print(f"  бүлэг {fold + 1}/{args.folds} боллоо")
    table, talk_seconds = make_table(tally, fold_recall)
    threshold = args.threshold or pick_threshold(table)

    print("4/4 Эцсийн загварыг бүх бичлэгээр сургаж байна...")
    pos, hard, easy = training_set(items)
    network, params = train_network(pos, hard, easy, args.steps, args.hidden, args.seed)
    others_result = None
    if others:
        found = np.mean([best_score(network, it["test"]) >= threshold for it in others])
        found_noisy = np.mean([best_score(network, it["test_noisy"]) >= threshold for it in others])
        others_result = {"files": len(others), "recall": float(found), "recall_noisy_10db": float(found_noisy)}

    own = sum(1 for it in items if it["group"] == "hey")
    print(
        f"\n  Шалгасан (бүгд нэг удаа, сураагүй загвараар): «Hey Marco» {own}, "
        f"төстэй үг {len(data['similar']) + len(data['synth_not'])}, яриа {talk_seconds / 60:.1f} мин"
    )
    print("  Босго   Таних (±)        Чимээтэй  Төстэй үг  «Hey Mar»  Буруу/цаг")
    for r in table:
        mark = "  ←" if abs(r["threshold"] - threshold) < 1e-6 else ""
        fph = "   -" if r["false_per_hour"] is None else f"{r['false_per_hour']:5.1f}"
        std = "" if r["recall_std_over_folds"] is None else f"±{r['recall_std_over_folds'] * 100:4.1f}"
        print(
            f"  {r['threshold']:.2f}   {pct(r['recall'])} {std:6s}   {pct(r['recall_noisy_10db'])}   "
            f"{pct(r['similar_false'])}    {pct(r['half_word_false'])}    {fph}{mark}"
        )
    if others_result:
        print(
            f"  Бусад хүмүүс ({others_result['files']} бичлэг, эцсийн загвар): таних {pct(others_result['recall'])}, "
            f"чимээтэй {pct(others_result['recall_noisy_10db'])}"
        )
    if talk_seconds / 60 < 30:
        print(f"  (Яриа {talk_seconds / 60:.0f} минут: Буруу/цаг-ийг найдвартай хэмжихэд 30+ минут хэрэгтэй.)")

    np.savez(MODEL, **params, threshold=np.float32(threshold))
    REPORT.write_text(
        json.dumps(
            {
                "trained_at": time.strftime("%Y-%m-%d %H:%M"),
                "method": f"{args.folds}-fold cross-validation by file; final model trained on all files",
                "threshold": threshold,
                "files": {k: len(v) for k, v in data.items()},
                "skipped_bad_takes": [name for name, _ in bad],
                "test_talk_minutes": round(talk_seconds / 60, 1),
                "train_windows": {"hey": len(pos), "similar": len(hard), "other": len(easy)},
                "network": f"{16 * 96} -> {args.hidden} -> 1 (ReLU, sigmoid), {args.steps} steps",
                "others": others_result,
                "table": table,
                "seconds": round(time.time() - started),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"\nБоллоо ({time.time() - started:.0f} с). Босго {threshold} → {MODEL.relative_to(HERE.parent)}")
    print("Серверээ дахин асаахад Марко энэ загварыг ашиглана. Шууд турших: python wakeword/test.py")


if __name__ == "__main__":
    main()

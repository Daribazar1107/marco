"""«Hey Marco» detector that runs on this Mac: no internet, no Chimege.

    sound (16 kHz) -> mel spectrogram -> speech embeddings -> our small network -> score 0..1

The first two steps are openWakeWord's ready-made models (marco/wakeword/features/*.onnx),
trained on a lot of speech. Only the last step is ours: a small neural network trained
on the user's own «Hey Marco» recordings (marco/wakeword/train.py).

Every 80 ms of sound becomes one embedding (96 numbers). The network looks at the last
16 embeddings (about 2 seconds) and says how sure it is that they end with «Hey Marco».

This file uses only numpy and onnxruntime, so the training scripts can import it too:
training and the server must turn sound into numbers in exactly the same way.
"""

import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / "wakeword"  # marco/wakeword
FEATURES_DIR = ROOT / "features"
MODEL_PATH = ROOT / "hey_marco.npz"
FEATURE_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/{}.onnx"

RATE = 16000
WINDOW = 16  # embeddings the network sees at once (~2 s of sound)
STEP = 0.08  # one embedding every 80 ms
PAD_BEFORE = 1.0  # seconds of silence added in front, so a short clip still fills a window
PAD_AFTER = 0.2


# ---------- sound files ----------


def read_audio(path: Path | str) -> np.ndarray:
    """Any sound file (wav, mp3, m4a...) -> 16 kHz mono samples between -1 and 1."""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        with wave.open(str(path)) as f:
            if f.getframerate() == RATE and f.getnchannels() == 1 and f.getsampwidth() == 2:
                return np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
    import av  # other formats / rates: decode with PyAV (already used by app/voice.py)

    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    pcm = bytearray()
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            for piece in resampler.resample(frame):
                pcm += bytes(piece.planes[0])[: piece.samples * 2]
    for piece in resampler.resample(None):
        pcm += bytes(piece.planes[0])[: piece.samples * 2]
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768


def write_wav(path: Path | str, samples: np.ndarray) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


# ---------- sound -> embeddings (openWakeWord's models) ----------


def download_features(folder: Path = FEATURES_DIR) -> None:
    """Get the two openWakeWord models once (~2.4 MB)."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("melspectrogram", "embedding_model"):
        target = folder / f"{name}.onnx"
        if target.exists():
            continue
        import httpx

        print(f"Downloading {name}.onnx ...")
        response = httpx.get(FEATURE_URL.format(name), follow_redirects=True, timeout=60)
        response.raise_for_status()
        target.write_bytes(response.content)


class Features:
    def __init__(self, folder: Path = FEATURES_DIR):
        import onnxruntime as ort

        download_features(folder)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1  # small models: one thread is fastest
        options.inter_op_num_threads = 1
        cpu = ["CPUExecutionProvider"]
        self.mel = ort.InferenceSession(str(folder / "melspectrogram.onnx"), options, providers=cpu)
        self.emb = ort.InferenceSession(str(folder / "embedding_model.onnx"), options, providers=cpu)

    def embeddings(self, samples: np.ndarray) -> np.ndarray:
        """Samples (-1..1) -> (n, 96): one embedding per 80 ms."""
        audio = (np.clip(samples, -1, 1) * 32767).astype(np.float32)[None, :]
        if audio.shape[1] < RATE // 10:
            return np.zeros((0, 96), np.float32)
        mel = self.mel.run(None, {"input": audio})[0].reshape(-1, 32) / 10 + 2  # openWakeWord's scaling
        if len(mel) < 76:  # shorter than one embedding (0.775 s)
            return np.zeros((0, 96), np.float32)
        frames = np.lib.stride_tricks.sliding_window_view(mel, 76, axis=0)[::8]  # (n, 32, 76)
        batch = np.ascontiguousarray(frames.transpose(0, 2, 1)[..., None], dtype=np.float32)
        return self.emb.run(None, {"input_1": batch})[0].reshape(-1, 96)

    def windows(self, samples: np.ndarray, pad: bool = True) -> tuple[np.ndarray, np.ndarray]:
        """All 2-second windows of a clip, one every 80 ms.
        Returns (n, 16, 96) and when each window ends, in seconds from the clip's start."""
        before = int(PAD_BEFORE * RATE) if pad else 0
        after = int(PAD_AFTER * RATE) if pad else 0
        audio = np.concatenate([np.zeros(before, np.float32), samples.astype(np.float32), np.zeros(after, np.float32)])
        emb = self.embeddings(audio)
        if len(emb) < WINDOW:
            return np.zeros((0, WINDOW, 96), np.float32), np.zeros(0)
        wins = np.lib.stride_tricks.sliding_window_view(emb, WINDOW, axis=0).transpose(0, 2, 1)
        last = np.arange(WINDOW - 1, len(emb))  # index of each window's last embedding
        ends = last * STEP + 0.775 - before / RATE
        return np.ascontiguousarray(wins, dtype=np.float32), ends


# ---------- our network ----------


class Network:
    """1536 numbers (16 x 96) -> 64 -> 1. Small enough to train in a few minutes on a laptop."""

    KEYS = ("w1", "b1", "w2", "b2", "mean", "std")

    def __init__(self, params: dict):
        for key in self.KEYS:
            setattr(self, key, np.asarray(params[key], np.float32))

    def scores(self, windows: np.ndarray) -> np.ndarray:
        x = (windows.reshape(len(windows), -1) - self.mean) / self.std
        hidden = np.maximum(x @ self.w1 + self.b1, 0)
        logit = (hidden @ self.w2 + self.b2)[:, 0]
        return 1 / (1 + np.exp(-np.clip(logit, -30, 30)))


class Detector:
    def __init__(self, model_path: Path | str = MODEL_PATH, threshold: float = 0):
        data = np.load(model_path)
        self.network = Network({key: data[key] for key in Network.KEYS})
        self.threshold = threshold or float(data["threshold"])
        self.features = Features()

    def scores(self, samples: np.ndarray, pad: bool = True) -> tuple[np.ndarray, np.ndarray]:
        windows, ends = self.features.windows(samples, pad)
        if not len(windows):
            return np.zeros(0), ends
        return self.network.scores(windows), ends

    def detect(self, samples: np.ndarray) -> tuple[float, float | None]:
        """(highest score, when «Hey Marco» ended in seconds), or (score, None) if it wasn't said."""
        scores, ends = self.scores(samples)
        if not len(scores):
            return 0.0, None
        hits = np.flatnonzero(scores >= self.threshold)
        return float(scores.max()), (float(ends[hits[0]]) if len(hits) else None)


@lru_cache(maxsize=4)
def get_detector(model_path: str = "", threshold: float = 0) -> Detector | None:
    """The trained detector, or None if there is no model yet (then wake.py uses speech-to-text)."""
    path = Path(model_path) if model_path else MODEL_PATH
    if not path.exists():
        return None
    return Detector(path, threshold)

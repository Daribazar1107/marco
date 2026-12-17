// Wake word («Марко»): listen all the time, and when someone speaks, send that short
// piece to /api/wake. The server's speech-to-text (Chimege or local Whisper) checks if it starts with the wake word.
//
//   microphone -> AudioWorklet (raw samples) -> voice detector -> 0.3-8 s piece -> WAV -> /api/wake
//
// Silence is never sent. Nothing is sent while Marco is busy, speaking or recording.
import { useCallback, useEffect, useRef, useState } from "react";
import { apiRaw } from "./api";
import { micError } from "./micError";

export type WakeState = "off" | "starting" | "listening" | "blocked" | "error";

interface WakeResult {
  text: string;
  wake: boolean;
  command: string; // what came after «Марко», may be empty
}

interface Options {
  enabled: boolean;
  paused: boolean; // Marco is busy / speaking / recording: don't listen
  words: string; // "Марко" or "Марко, Марк"
  onWake: (command: string) => void;
  onError: (message: string) => void;
}

// The voice detector, in seconds
const PREROLL = 0.4; // keep this much from before the speech started (the "М" of «Марко»)
const START_AFTER = 0.1; // loud for this long = speech started
const END_AFTER = 0.7; // quiet for this long = speech ended
const MIN_SPEECH = 0.3; // shorter = a click or a cough, ignore
const MAX_SPEECH = 8; // longer = send what we have
const TARGET_RATE = 16000; // Whisper's sample rate: smaller uploads

// Runs in the audio thread: hands raw samples to the page in chunks of 1024
const WORKLET = `
class MarcoTap extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(1024); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.buf[this.n++] = ch[i];
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
    }
    return true;
  }
}
registerProcessor("marco-tap", MarcoTap);
`;

/** Float samples -> 16 kHz mono 16-bit WAV file */
function toWav(chunks: Float32Array[], rate: number): Blob {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const input = new Float32Array(total);
  let at = 0;
  for (const c of chunks) {
    input.set(c, at);
    at += c.length;
  }
  const ratio = rate / TARGET_RATE;
  const length = Math.floor(total / ratio);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const text = (offset: number, s: string) => [...s].forEach((ch, i) => view.setUint8(offset + i, ch.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, TARGET_RATE, true);
  view.setUint32(28, TARGET_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, length * 2, true);
  for (let i = 0; i < length; i++) {
    // average the samples that fall into this output sample (simple downsampling)
    const from = Math.floor(i * ratio);
    const to = Math.max(from + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = from; j < to; j++) sum += input[j];
    const v = Math.max(-1, Math.min(1, sum / (to - from)));
    view.setInt16(44 + i * 2, v * 32767, true);
  }
  return new Blob([view], { type: "audio/wav" });
}

export function useWakeWord({ enabled, paused, words, onWake, onError }: Options) {
  const [state, setState] = useState<WakeState>("off");
  const ctxRef = useRef<AudioContext | null>(null);
  const live = useRef({ paused, words, onWake, onError });
  live.current = { paused, words, onWake, onError };

  useEffect(() => {
    if (!enabled) {
      setState("off");
      return;
    }
    let stopped = false;
    let stream: MediaStream | null = null;
    let ctx: AudioContext | null = null;
    let unlock = () => {};
    setState("starting");

    // ---- the voice detector
    let floor = 0.01; // background noise level, learned while quiet
    let speaking = false;
    let loudFor = 0;
    let quietFor = 0;
    let preroll: Float32Array[] = [];
    let speech: Float32Array[] = [];
    let speechSeconds = 0;
    let checking = false; // one /api/wake at a time

    function reset() {
      speaking = false;
      loudFor = quietFor = speechSeconds = 0;
      speech = [];
    }

    async function send(chunks: Float32Array[], rate: number) {
      if (checking) return;
      checking = true;
      try {
        const form = new FormData();
        form.append("audio", toWav(chunks, rate), "wake.wav");
        form.append("words", live.current.words);
        const result = (await (await apiRaw("/api/wake", { method: "POST", body: form })).json()) as WakeResult;
        if (result.wake && !stopped && !live.current.paused) live.current.onWake(result.command);
      } catch (error) {
        live.current.onError((error as Error).message);
      }
      checking = false;
    }

    function onChunk(chunk: Float32Array, rate: number) {
      if (live.current.paused) {
        reset();
        preroll = [];
        return;
      }
      const seconds = chunk.length / rate;
      let sum = 0;
      for (const v of chunk) sum += v * v;
      const rms = Math.sqrt(sum / chunk.length);
      const threshold = Math.min(0.2, Math.max(0.012, floor * 3));

      if (!speaking) {
        preroll.push(chunk);
        while (preroll.length * seconds > PREROLL) preroll.shift();
        if (rms > threshold) {
          loudFor += seconds;
          if (loudFor >= START_AFTER) {
            speaking = true;
            speech = [...preroll];
            speechSeconds = loudFor;
            preroll = [];
          }
        } else {
          loudFor = 0;
          floor = floor * 0.97 + rms * 0.03;
        }
        return;
      }

      speech.push(chunk);
      speechSeconds += seconds;
      quietFor = rms < threshold * 0.8 ? quietFor + seconds : 0;
      if (quietFor >= END_AFTER || speechSeconds >= MAX_SPEECH) {
        const piece = speech;
        const long = speechSeconds - quietFor;
        reset();
        if (long >= MIN_SPEECH) send(piece, rate);
      }
    }

    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
        if (stopped) return;
        ctx = new AudioContext();
        ctxRef.current = ctx;
        const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
        await ctx.audioWorklet.addModule(url);
        URL.revokeObjectURL(url);
        if (stopped) return;
        const tap = new AudioWorkletNode(ctx, "marco-tap");
        const rate = ctx.sampleRate;
        tap.port.onmessage = (event: MessageEvent<Float32Array>) => onChunk(event.data, rate);
        ctx.createMediaStreamSource(stream).connect(tap);

        // Browsers may keep audio off until the user clicks once on the page
        const running = () => setState(ctx?.state === "running" ? "listening" : "blocked");
        ctx.onstatechange = running;
        running();
        if (ctx.state !== "running") {
          unlock = () => {
            ctx?.resume();
            document.removeEventListener("pointerdown", unlock);
            document.removeEventListener("keydown", unlock);
          };
          document.addEventListener("pointerdown", unlock);
          document.addEventListener("keydown", unlock);
        }
      } catch (error) {
        if (stopped) return;
        setState("error");
        console.warn("wake word:", error);
        live.current.onError("Дуудах үг: " + micError(error));
      }
    })();

    return () => {
      stopped = true;
      unlock();
      stream?.getTracks().forEach((track) => track.stop());
      ctx?.close();
      ctxRef.current = null;
    };
  }, [enabled]);

  /** Short "I'm listening" sound after «Марко» */
  const chime = useCallback(() => {
    const ctx = ctxRef.current;
    if (!ctx || ctx.state !== "running") return;
    const now = ctx.currentTime;
    [880, 1320].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0, now + i * 0.12);
      gain.gain.linearRampToValueAtTime(0.12, now + i * 0.12 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.12 + 0.18);
      osc.connect(gain).connect(ctx.destination);
      osc.start(now + i * 0.12);
      osc.stop(now + i * 0.12 + 0.2);
    });
  }, []);

  return { state, chime };
}

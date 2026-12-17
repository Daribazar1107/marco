// Microphone recording with a live level meter (the red bars), max 15 seconds.
// start(true) = hands-free (after «Марко»): stops by itself when the user goes quiet.
import { useCallback, useEffect, useRef, useState } from "react";
import { micError } from "./micError";

export const MAX_SECONDS = 15;
export const BAR_COUNT = 48;

// Hands-free: stop after this much quiet once speech was heard (ms)...
const QUIET_STOP = 1400;
// ...or give up if nothing is said at all
const NOTHING_SAID = 5000;
const SPEECH_LEVEL = 0.15; // bar height 0..1 that counts as speech

function pickMimeType(): string {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  return types.find((t) => MediaRecorder.isTypeSupported(t)) || "";
}

interface Options {
  onRecorded: (blob: Blob) => void;
  onError: (message: string) => void;
  onStart?: () => void;
  onNothingSaid?: () => void; // hands-free recording where the user said nothing
}

export function useRecorder(options: Options) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>(() => new Array(BAR_COUNT).fill(0));

  const recorder = useRef<MediaRecorder | null>(null);
  const audioCtx = useRef<AudioContext | null>(null);
  const frame = useRef(0);
  const ticker = useRef(0);
  const stopTimer = useRef(0);
  const discard = useRef(false);
  // latest callbacks, so the recorder's onstop never calls an old one
  const callbacks = useRef(options);
  callbacks.current = options;

  const stop = useCallback(() => {
    clearTimeout(stopTimer.current);
    clearInterval(ticker.current);
    setRecording(false);
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  function startMeter(stream: MediaStream, handsFree: boolean) {
    const history = new Array(BAR_COUNT).fill(0);
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    audioCtx.current = ctx;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Uint8Array(analyser.fftSize);
    let last = 0;
    const began = performance.now();
    let heard = false;
    let lastLoud = began;
    const draw = (time: number) => {
      frame.current = requestAnimationFrame(draw);
      if (time - last < 60) return;
      last = time;
      analyser.getByteTimeDomainData(data);
      let sum = 0;
      for (const v of data) sum += (v - 128) * (v - 128);
      const level = Math.min(1, (Math.sqrt(sum / data.length) / 128) * 4);
      history.push(level); // newest loudness enters on the right
      history.shift();
      setLevels([...history]);

      if (!handsFree) return;
      if (level > SPEECH_LEVEL) {
        heard = true;
        lastLoud = time;
      }
      if (heard && time - lastLoud > QUIET_STOP) stop();
      if (!heard && time - began > NOTHING_SAID) {
        discard.current = true;
        stop();
      }
    };
    frame.current = requestAnimationFrame(draw);
  }

  function stopMeter() {
    cancelAnimationFrame(frame.current);
    audioCtx.current?.close();
    audioCtx.current = null;
    setLevels(new Array(BAR_COUNT).fill(0));
  }

  const start = useCallback(
    async (handsFree = false) => {
      if (recorder.current?.state === "recording") return;
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
        });
      } catch (error) {
        console.warn("getUserMedia:", error);
        callbacks.current.onError(micError(error));
        return;
      }
      callbacks.current.onStart?.();
      discard.current = false;
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream, { mimeType: pickMimeType() });
      rec.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        stopMeter();
        if (discard.current) callbacks.current.onNothingSaid?.();
        else callbacks.current.onRecorded(new Blob(chunks, { type: rec.mimeType }));
      };
      recorder.current = rec;
      rec.start();
      startMeter(stream, handsFree);

      setRecording(true);
      setSeconds(0);
      const began = Date.now();
      ticker.current = window.setInterval(() => setSeconds(Math.floor((Date.now() - began) / 1000)), 250);
      stopTimer.current = window.setTimeout(stop, MAX_SECONDS * 1000);
    },
    [stop],
  );

  const toggle = useCallback(() => {
    if (recorder.current?.state === "recording") stop();
    else start(false);
  }, [start, stop]);

  // leaving the page while recording: release the microphone
  useEffect(
    () => () => {
      clearTimeout(stopTimer.current);
      clearInterval(ticker.current);
      cancelAnimationFrame(frame.current);
      if (recorder.current?.state === "recording") {
        recorder.current.onstop = null;
        recorder.current.stream.getTracks().forEach((track) => track.stop());
        recorder.current.stop();
      }
      audioCtx.current?.close();
    },
    [],
  );

  return { recording, seconds, levels, toggle, start };
}

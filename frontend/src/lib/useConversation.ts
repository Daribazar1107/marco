// Everything about the open conversation: messages, sending text or voice,
// the "Илгээх / Цуцлах" confirm card, playing Marco's voice.
import { useCallback, useRef, useState } from "react";
import { api } from "./api";
import type { AnswerResponse, ConfirmResponse, PendingAction, StoredMessage, ToolStep } from "./types";

export interface UserMsg {
  id: number;
  kind: "user";
  text: string;
}

export interface BotMsg {
  id: number;
  kind: "bot";
  state: "thinking" | "done" | "error";
  text: string;
  audio?: string | null;
  steps?: ToolStep[];
  pending?: PendingAction | null;
  decision?: "approved" | "cancelled"; // after the user pressed a button on the confirm card
  deciding?: boolean;
}

export type ChatMsg = UserMsg | BotMsg;

let nextId = 1;
const newId = () => nextId++;

interface Options {
  voice: string; // prefs.voice
  autoplay: boolean; // prefs.autoplay
  onNewConversation: () => void; // refresh the sidebar
}

export function useConversation({ voice, autoplay, onNewConversation }: Options) {
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatusText] = useState({ text: "", isError: false });
  const [jump, setJump] = useState(0); // changes when a whole conversation is loaded (scroll without animation)
  const [speaking, setSpeaking] = useState(false); // Marco's voice is playing (the wake word must not hear it)
  const player = useRef<HTMLAudioElement | null>(null);
  const idRef = useRef<number | null>(null); // conversationId for async code
  idRef.current = conversationId;

  const setStatus = useCallback((text: string, isError = false) => setStatusText({ text, isError }), []);

  const stopAudio = useCallback(() => player.current?.pause(), []);

  // Resolves when the sound has finished (or stopped, or failed)
  const playUrl = useCallback(
    (url: string) =>
      new Promise<void>((resolve) => {
        player.current?.pause();
        const audio = new Audio(url);
        const done = () => {
          setSpeaking(false);
          resolve();
        };
        audio.onplaying = () => setSpeaking(true);
        audio.onpause = audio.onended = audio.onerror = done;
        player.current = audio;
        audio.play().catch(done);
      }),
    [],
  );

  const play = useCallback(
    (audioBase64?: string | null) => {
      if (!audioBase64) return;
      const type = audioBase64.startsWith("UklGR") ? "audio/wav" : "audio/mpeg"; // "RIFF" = WAV from Chimege
      void playUrl("data:" + type + ";base64," + audioBase64);
    },
    [playUrl],
  );

  const playBlob = useCallback((blob: Blob) => void playUrl(URL.createObjectURL(blob)), [playUrl]);

  const updateBot = (id: number, change: Partial<BotMsg>) =>
    setMessages((list) => list.map((m) => (m.id === id && m.kind === "bot" ? { ...m, ...change } : m)));

  function thinkingBot(): BotMsg {
    return { id: newId(), kind: "bot", state: "thinking", text: "" };
  }

  function showAnswer(botId: number, data: AnswerResponse, heard: boolean) {
    const isNew = idRef.current !== data.conversation_id;
    setConversationId(data.conversation_id);
    setMessages((list) => {
      let next = list.map((m) =>
        m.id === botId
          ? ({
              ...m,
              state: "done",
              text: data.reply_text,
              audio: data.audio_base64,
              steps: data.steps,
              pending: data.pending_action,
            } as BotMsg)
          : m,
      );
      if (heard) {
        // voice: show what Marco heard, before the answer
        const at = next.findIndex((m) => m.id === botId);
        const userMsg: UserMsg = { id: newId(), kind: "user", text: data.user_text || "(юу ч сонсогдсонгүй)" };
        next = [...next.slice(0, at), userMsg, ...next.slice(at)];
      }
      return next;
    });
    if (autoplay) play(data.audio_base64);
    if (isNew) onNewConversation();
  }

  async function sendText(text: string) {
    if (!text || busy) return;
    setBusy(true);
    setStatus("");
    const bot = thinkingBot();
    setMessages((list) => [...list, { id: newId(), kind: "user", text }, bot]);
    try {
      const data = await api<AnswerResponse>("/api/chat", {
        method: "POST",
        json: { text, conversation_id: idRef.current, voice },
      });
      showAnswer(bot.id, data, false);
    } catch (error) {
      updateBot(bot.id, { state: "error", text: (error as Error).message });
    }
    setBusy(false);
  }

  async function sendVoice(blob: Blob) {
    if (blob.size < 2000) {
      setStatus("Бичлэг хэт богино байлаа. Дахин дараад ярина уу.");
      return;
    }
    setBusy(true);
    const bot = thinkingBot();
    setMessages((list) => [...list, bot]);
    const form = new FormData();
    form.append("audio", blob, blob.type.includes("mp4") ? "voice.mp4" : "voice.webm");
    if (idRef.current) form.append("conversation_id", String(idRef.current));
    form.append("voice", voice);
    try {
      showAnswer(bot.id, await api<AnswerResponse>("/api/voice", { method: "POST", body: form }), true);
    } catch (error) {
      updateBot(bot.id, { state: "error", text: (error as Error).message });
    }
    setBusy(false);
  }

  /** "Илгээх" (approve) or "Цуцлах" on the confirm card of message cardId */
  async function decide(cardId: number, actionId: string, approve: boolean) {
    updateBot(cardId, { deciding: true });
    const bot = thinkingBot();
    setMessages((list) => [...list, bot]);
    try {
      const data = await api<ConfirmResponse>("/api/confirm", {
        method: "POST",
        json: { action_id: actionId, approve, conversation_id: idRef.current, voice },
      });
      updateBot(cardId, { deciding: false, decision: approve ? "approved" : "cancelled" });
      updateBot(bot.id, { state: "done", text: data.reply_text, audio: data.audio_base64 });
      if (autoplay) play(data.audio_base64);
    } catch (error) {
      updateBot(cardId, { deciding: false });
      updateBot(bot.id, { state: "error", text: (error as Error).message });
    }
  }

  async function open(id: number) {
    const data = await api<{ messages: StoredMessage[] }>("/api/conversations/" + id);
    setConversationId(id);
    setMessages(
      data.messages.map((m): ChatMsg =>
        m.sender === "user"
          ? { id: newId(), kind: "user", text: m.text }
          : { id: newId(), kind: "bot", state: "done", text: m.text },
      ),
    );
    setJump((n) => n + 1);
    setStatus("");
  }

  function clear() {
    setConversationId(null);
    setMessages([]);
  }

  return {
    conversationId,
    messages,
    busy,
    speaking,
    status,
    jump,
    setStatus,
    sendText,
    sendVoice,
    decide,
    open,
    clear,
    play,
    playBlob,
    playUrl,
    stopAudio,
  };
}

export type Conversation = ReturnType<typeof useConversation>;

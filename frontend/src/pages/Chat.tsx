// The chat: greeting + example commands, messages, and the composer with the mic.
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Cat, Icon } from "../components/Icon";
import Message from "../components/Message";
import type { Prefs } from "../lib/prefs";
import type { Interest, View } from "../lib/types";
import type { Conversation } from "../lib/useConversation";
import { useRecorder } from "../lib/useRecorder";
import { useWakeWord } from "../lib/useWakeWord";
import { prepareWakeReplies, wakeReply } from "../lib/wakeReply";

// Example commands on the empty screen, for what the user picked in "Танилцъя" step 1
const IDEAS: Record<Interest, string[]> = {
  calendar: ["Маргааш юу байгаа вэ?", "Баасан гарагт 3 цагт хурал товлооч"],
  email: ["Болдод маргааш уулзъя гэж мэйл бич"],
  contacts: ["Болдын имэйл хаяг юу вэ?"],
};

function greeting(name: string): string {
  const hour = new Date().getHours();
  const part = hour < 11 ? "Өглөөний мэнд" : hour < 18 ? "Өдрийн мэнд" : "Оройн мэнд";
  return name ? part + ", " + name : part;
}

interface Props {
  chat: Conversation;
  prefs: Prefs;
  name: string;
  interests: Interest[];
  googleConnected: boolean | null;
  focusKey: number;
  onOpenNav: () => void;
  onExpand: () => void;
  onNewChat: () => void;
  onShow: (view: View) => void;
}

export default function Chat({ chat, prefs, name, interests, googleConnected, focusKey, ...nav }: Props) {
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const empty = chat.messages.length === 0;

  const recorder = useRecorder({
    onRecorded: (blob) => chat.sendVoice(blob),
    onError: (message) => chat.setStatus(message, true),
    onStart: () => {
      chat.stopAudio();
      chat.setStatus("");
    },
    onNothingSaid: () => chat.setStatus("Юу ч сонсогдсонгүй. Дахин «" + wakeName + "» гэж дуудаарай."),
  });

  // Wake word: «Hey Marco» -> Marco answers («Тийм ээ?») and listens hands-free;
  // «Hey Marco, <command>» -> send the command
  const wakeName = prefs.wakeWords.split(",")[0].trim() || "Hey Marco";
  const wake = useWakeWord({
    enabled: prefs.wakeEnabled,
    paused: chat.busy || recorder.recording || chat.speaking,
    words: prefs.wakeWords,
    onWake: async (command) => {
      if (command.length >= 2) {
        send(command);
        return;
      }
      chat.setStatus("Сонсож байна...");
      const reply = await wakeReply(name, prefs.voice);
      if (reply) await chat.playUrl(reply); // the wake word is paused while Marco speaks
      else wake.chime();
      recorder.start(true); // after the answer, so the microphone doesn't record Marco
    },
    onError: (message) => chat.setStatus(message, true),
  });

  // make Marco's answers to «Hey Marco» ahead of time, so they play right away
  useEffect(() => {
    if (prefs.wakeEnabled) prepareWakeReplies(name, prefs.voice);
  }, [prefs.wakeEnabled, prefs.voice, name]);

  const toggleMic = () => {
    if (!chat.busy) recorder.toggle();
  };

  // focus the message box on "Шинэ яриа"
  useEffect(() => {
    inputRef.current?.focus();
  }, [focusKey]);

  // new message -> scroll down smoothly; a loaded conversation -> jump to the end
  const lastJump = useRef(chat.jump);
  useLayoutEffect(() => {
    const box = scrollRef.current;
    if (!box) return;
    const smooth = lastJump.current === chat.jump;
    lastJump.current = chat.jump;
    box.scrollTo({ top: box.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, [chat.messages, chat.jump]);

  // grow the text box with its text
  useLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 200) + "px";
  }, [text]);

  // Space = talk (when not typing)
  const keyState = useRef({ text, spaceKey: prefs.spaceKey, toggleMic });
  keyState.current = { text, spaceKey: prefs.spaceKey, toggleMic };
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      const { text, spaceKey, toggleMic } = keyState.current;
      const target = event.target as HTMLElement;
      const typing =
        ["INPUT", "TEXTAREA"].includes(target.tagName) && !(target === inputRef.current && text === "");
      if (event.code === "Space" && spaceKey && !event.repeat && !typing && !document.querySelector(".onboard")) {
        event.preventDefault();
        toggleMic();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function send(value: string) {
    const clean = value.trim();
    if (!clean || chat.busy) return;
    setText("");
    await chat.sendText(clean);
    inputRef.current?.focus();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    send(text);
  }

  function enterSends(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(text);
    }
  }

  const hint =
    wake.state === "listening"
      ? "«" + wakeName + "» гэж дуудах" + (prefs.spaceKey ? ", Space — ярих" : "") + ", Enter — илгээх"
      : wake.state === "blocked"
        ? "Дуудах үгийг асаахын тулд хуудсан дээр нэг дарна уу"
        : prefs.spaceKey
          ? "Space — ярих, Enter — илгээх"
          : "Enter — илгээх";

  const ideaKeys = interests.length ? interests : (Object.keys(IDEAS) as Interest[]);
  const ideas = ideaKeys.flatMap((key) => IDEAS[key] ?? []).slice(0, 4);
  const ready = text.trim().length > 0 && !chat.busy;

  return (
    <main className={"main view" + (empty ? " is-empty" : "")}>
      <div className="topbar">
        <button className="openNav" aria-label="Цэс" onClick={nav.onOpenNav}>
          <Icon name="menu" />
        </button>
        <span className="brand">
          <Cat size={24} />
          Марко
        </span>
      </div>
      <div className="reopen">
        <button className="icon-btn" title="Цэс нээх" aria-label="Цэс нээх" onClick={nav.onExpand}>
          <Icon name="panel" />
        </button>
        <button className="icon-btn" title="Шинэ яриа" aria-label="Шинэ яриа" onClick={nav.onNewChat}>
          <Icon name="edit" />
        </button>
      </div>

      <div className="scroll" ref={scrollRef}>
        <div className="column">
          {empty && (
            <div className="hello">
              <h1>{greeting(name)}</h1>
              <div className="ideas">
                {ideas.map((idea) => (
                  <button key={idea} type="button" onClick={() => send(idea)}>
                    {idea}
                  </button>
                ))}
              </div>
              {googleConnected === false && (
                <p className="gnote">
                  Хуанли, имэйлтэй ажиллахын тулд{" "}
                  <button className="link" onClick={() => nav.onShow("connections")}>
                    Google бүртгэлээ холбоно уу
                  </button>
                  .
                </p>
              )}
            </div>
          )}
          <div className="thread">
            {chat.messages.map((message) => (
              <Message key={message.id} message={message} onPlay={chat.play} onDecide={chat.decide} />
            ))}
          </div>
        </div>
      </div>

      <div className="dock">
        <form className={"composer" + (recorder.recording ? " recording" : "")} onSubmit={submit}>
          <textarea
            ref={inputRef}
            rows={1}
            placeholder="Маркод юу хийлгэх вэ?"
            maxLength={1000}
            aria-label="Мессеж"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={enterSends}
          />
          <div className="meter" aria-live="polite">
            <span className="rec-time">0:{String(recorder.seconds).padStart(2, "0")}</span>
            <div className="bars">
              {recorder.levels.map((level, i) => (
                <span key={i} style={{ height: Math.max(3, level * 40) + "px" }} />
              ))}
            </div>
          </div>
          <div className="composer-row">
            <span className={"hint" + (wake.state === "listening" ? " wake-on" : "")}>{hint}</span>
            <button type="submit" className={"round send" + (ready ? " ready" : "")} aria-label="Илгээх" disabled={!ready}>
              <Icon name="up" />
            </button>
            <button
              type="button"
              className="round mic"
              aria-label={recorder.recording ? "Зогсоох" : "Ярих"}
              disabled={chat.busy}
              onClick={toggleMic}
            >
              <Icon name={recorder.recording ? "stop" : "mic"} />
            </button>
          </div>
        </form>
        <div className={"foot" + (chat.status.isError ? " error" : "")} role="status">
          {chat.status.text}
        </div>
      </div>
    </main>
  );
}

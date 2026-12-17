// One message in the chat: the user's bubble, or Marco's answer with
// the 🔧 tool details, the Сонсох / Хуулах buttons and the confirm card.
import { useState } from "react";
import type { BotMsg, ChatMsg } from "../lib/useConversation";
import type { PendingAction, ToolStep } from "../lib/types";
import { Cat, Icon } from "./Icon";

const TOOL_NAMES: Record<string, string> = {
  create_calendar_event: "Хуанлид нэмсэн",
  list_calendar_events: "Хуанли шалгасан",
  search_contacts: "Харилцагч хайсан",
  draft_email: "Ноорог хадгалсан",
  send_email: "Имэйл бэлдсэн",
  web_search: "Вэбээс хайсан",
  read_webpage: "Вэб хуудас уншсан",
  calculate: "Тооцоолсон",
  // this Mac (app/mac.py)
  open_app: "Апп нээсэн",
  quit_app: "Апп хаасан",
  set_volume: "Дуу тохируулсан",
  create_reminder: "Сануулга нэмсэн",
  list_reminders: "Сануулга харсан",
  complete_reminder: "Сануулга дуусгасан",
  list_shortcuts: "Shortcuts харсан",
  run_shortcut: "Shortcut ажиллуулсан",
};

interface Props {
  message: ChatMsg;
  onPlay: (audio: string) => void;
  onDecide: (cardId: number, actionId: string, approve: boolean) => void;
}

export default function Message({ message, onPlay, onDecide }: Props) {
  if (message.kind === "user") return <div className="user-msg">{message.text}</div>;
  return (
    <div className="bot">
      <Cat size={30} />
      <div className="bot-body">
        <BotBody message={message} onPlay={onPlay} onDecide={onDecide} />
      </div>
    </div>
  );
}

function BotBody({ message, onPlay, onDecide }: { message: BotMsg } & Omit<Props, "message">) {
  if (message.state === "thinking") {
    return (
      <div className="thinking" aria-label="Марко бодож байна">
        <i />
        <i />
        <i />
      </div>
    );
  }
  if (message.state === "error") return <div className="bot-text fail">{message.text}</div>;
  return (
    <>
      {message.steps && message.steps.length > 0 && <Tools steps={message.steps} />}
      <div className="bot-text">{message.text}</div>
      <Actions text={message.text} audio={message.audio} onPlay={onPlay} />
      {message.pending && (
        <ConfirmCard
          action={message.pending}
          decision={message.decision}
          deciding={!!message.deciding}
          onDecide={(approve) => onDecide(message.id, message.pending!.id, approve)}
        />
      )}
    </>
  );
}

function Tools({ steps }: { steps: ToolStep[] }) {
  // send_email: "бэлдсэн" while it waits for the button, "илгээсэн" when it was sent right away
  const label = (s: ToolStep) => (s.tool === "send_email" && s.status === "ok" ? "Имэйл илгээсэн" : TOOL_NAMES[s.tool] || s.tool);
  const names = [...new Set(steps.map(label))];
  return (
    <details className="tools">
      <summary>
        <Icon name="tool" />
        <span>{names.join(", ")}</span>
      </summary>
      {steps.map((step, i) => (
        <div key={i} className={"step " + step.status}>
          {step.tool + "(" + JSON.stringify(step.args) + ")\n→ " + step.result}
        </div>
      ))}
    </details>
  );
}

function Actions({ text, audio, onPlay }: { text: string; audio?: string | null; onPlay: (audio: string) => void }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }
  return (
    <div className="actions">
      {audio && (
        <button onClick={() => onPlay(audio)}>
          <Icon name="play" />
          Сонсох
        </button>
      )}
      <button onClick={copy}>
        <Icon name="copy" />
        <span>{copied ? "Хууллаа" : "Хуулах"}</span>
      </button>
    </div>
  );
}

interface CardProps {
  action: PendingAction;
  decision?: "approved" | "cancelled";
  deciding: boolean;
  onDecide: (approve: boolean) => void;
}

function ConfirmCard({ action, decision, deciding, onDecide }: CardProps) {
  const email = action.tool === "send_email"; // other actions: something on this Mac
  return (
    <div className="confirm">
      <div className="what">{action.summary}</div>
      {action.args.body && <div className="body">{action.args.body}</div>}
      {decision ? (
        <div className="done">{decision === "approved" ? (email ? "Илгээхийг зөвшөөрсөн" : "Зөвшөөрсөн") : "Цуцалсан"}</div>
      ) : (
        <div className="row">
          <button className="btn" disabled={deciding} onClick={() => onDecide(true)}>
            {email ? "Илгээх" : "Зөвшөөрөх"}
          </button>
          <button className="btn ghost" disabled={deciding} onClick={() => onDecide(false)}>
            Цуцлах
          </button>
        </div>
      )}
    </div>
  );
}

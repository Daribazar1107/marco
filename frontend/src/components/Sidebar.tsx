// Left side: menu, conversation history with search, and the user at the bottom.
import { useRef, useState } from "react";
import type { ConversationItem, Role, View } from "../lib/types";
import { Cat, Icon } from "./Icon";

interface Props {
  email: string;
  role: Role;
  view: View;
  conversationId: number | null;
  history: ConversationItem[] | null; // null = could not load
  onNewChat: () => void;
  onShow: (view: View) => void;
  onOpen: (id: number) => void;
  onDelete: (item: ConversationItem) => void;
  onCollapse: () => void;
}

export default function Sidebar(props: Props) {
  const { email, role, view, conversationId, history } = props;
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  function toggleSearch() {
    if (searching) setQuery("");
    setSearching(!searching);
    if (!searching) setTimeout(() => searchRef.current?.focus());
  }

  const q = query.trim().toLowerCase();
  const shown = (history ?? []).filter((item) => !q || item.title.toLowerCase().includes(q));
  const avatar = email.replace(/[^a-zA-Zа-яА-ЯөүӨҮёЁ]/g, "").slice(0, 2).toUpperCase() || "?";
  const isActive = (v: View) => view === v && (v !== "chat" || conversationId === null);

  return (
    <aside className="sidebar">
      <div className="side-head">
        <span className="brand">
          <Cat size={28} />
          Марко
        </span>
        <button className="icon-btn" title="Яриа хайх" aria-label="Яриа хайх" aria-expanded={searching} onClick={toggleSearch}>
          <Icon name="search" />
        </button>
        <button className="icon-btn" id="collapse" title="Цэс хураах" aria-label="Цэс хураах" onClick={props.onCollapse}>
          <Icon name="panel" />
        </button>
      </div>

      {searching && (
        <div className="search">
          <input
            ref={searchRef}
            type="search"
            placeholder="Яриа хайх"
            aria-label="Яриа хайх"
            autoComplete="off"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && toggleSearch()}
          />
        </div>
      )}

      <nav className="menu" aria-label="Үндсэн цэс">
        <button className={"item" + (isActive("chat") ? " active" : "")} onClick={props.onNewChat}>
          <Icon name="edit" />
          Шинэ яриа
        </button>
        <button className={"item" + (isActive("connections") ? " active" : "")} onClick={() => props.onShow("connections")}>
          <Icon name="link" />
          Холболтууд
        </button>
        <button className={"item" + (isActive("settings") ? " active" : "")} onClick={() => props.onShow("settings")}>
          <Icon name="gear" />
          Тохиргоо
        </button>
      </nav>

      <nav className="history" aria-label="Сүүлийн яриа">
        <h2>Сүүлийн яриа</h2>
        {history === null && <p className="empty-list">Түүхийг ачаалж чадсангүй.</p>}
        {history?.length === 0 && <p className="empty-list">Ярианууд энд хадгалагдана.</p>}
        {shown.map((item) => (
          <div key={item.id} className={"conv" + (view === "chat" && item.id === conversationId ? " active" : "")}>
            <button className="open" title={item.title} onClick={() => props.onOpen(item.id)}>
              {item.title}
            </button>
            <button className="del" title="Устгах" aria-label={"Устгах: " + item.title} onClick={() => props.onDelete(item)}>
              <Icon name="trash" />
            </button>
          </div>
        ))}
        {q && history && history.length > 0 && shown.length === 0 && <p className="empty-list">Тохирох яриа олдсонгүй.</p>}
      </nav>

      <div className="me">
        <button title="Тохиргоо" onClick={() => props.onShow("settings")}>
          <span className="avatar">{avatar}</span>
          <span className="who">
            <span className="email">{email}</span>
            <span className="role">{role === "admin" ? "Админ" : "Хэрэглэгч"}</span>
          </span>
        </button>
      </div>
    </aside>
  );
}

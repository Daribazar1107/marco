// Холболтууд: connect or disconnect the Google account (Gmail, Calendar, Contacts).
import { useState, type CSSProperties } from "react";
import { Cat, Icon, type IconName } from "../components/Icon";
import { api } from "../lib/api";

const GOOGLE_ROWS: { name: string; desc: string; icon: IconName; color: string; find: string }[] = [
  { name: "Gmail", desc: "Имэйл бичих, таны зөвшөөрлөөр илгээх", icon: "mail", color: "#C5362B", find: "gmail имэйл мэйл илгээх ноорог" },
  { name: "Google Calendar", desc: "Уулзалт товлох, хуваарь харах", icon: "calendar", color: "#2F6FD6", find: "google calendar хуанли уулзалт хуваарь" },
  { name: "Google Contacts", desc: "Харилцагчийн имэйл хаяг хайх", icon: "user", color: "#1F8A70", find: "google contacts харилцагч хаяг" },
];

interface Props {
  connected: boolean | null; // null = could not check
  status: { text: string; isError: boolean };
  setStatus: (text: string, isError?: boolean) => void;
  onChanged: () => void;
  onOpenNav: () => void;
}

export default function Connections({ connected, status, setStatus, onChanged, onOpenNav }: Props) {
  const [query, setQuery] = useState("");

  async function connect() {
    try {
      window.location.href = (await api<{ url: string }>("/api/google/connect")).url;
    } catch (error) {
      setStatus((error as Error).message, true);
    }
  }

  async function disconnect() {
    if (!confirm("Google холболтыг салгах уу? Дараа нь хуанли, имэйл, харилцагчтай ажиллахгүй.")) return;
    try {
      await api("/api/google", { method: "DELETE" });
      setStatus("Google холболтыг салгалаа.");
    } catch (error) {
      setStatus((error as Error).message, true);
    }
    onChanged();
  }

  const q = query.trim().toLowerCase();
  const rows = GOOGLE_ROWS.filter((row) => !q || (row.find + " " + row.name + " " + row.desc).toLowerCase().includes(q));

  return (
    <section className="page view" aria-labelledby="connTitle">
      <div className="topbar">
        <button className="openNav" aria-label="Цэс" onClick={onOpenNav}>
          <Icon name="menu" />
        </button>
        <span className="brand">
          <Cat size={24} />
          Марко
        </span>
      </div>
      <div className="page-inner wide">
        <div className="page-head">
          <h1 id="connTitle">Холболтууд</h1>
          <label className="find">
            <Icon name="search" />
            <input
              type="search"
              placeholder="Холболт хайх"
              aria-label="Холболт хайх"
              autoComplete="off"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
        </div>
        <p className={"page-status" + (status.isError ? " error" : "")} role="status">
          {status.text}
        </p>

        {rows.length > 0 && (
          <section className="shelf" aria-labelledby="shelfGoogle">
            <div className="shelf-head">
              <h2 id="shelfGoogle">Google</h2>
              {connected !== null && (
                <button className={"pill-btn" + (connected ? "" : " dark")} onClick={connected ? disconnect : connect}>
                  {connected ? "Салгах" : "Холбох"}
                </button>
              )}
            </div>
            <div className="grid">
              {rows.map((row) => (
                <div className="tile-row" key={row.name}>
                  <span className="logo" style={{ "--c": row.color } as CSSProperties}>
                    <Icon name={row.icon} />
                  </span>
                  <div className="txt">
                    <div className="name">{row.name}</div>
                    <div className="desc">{row.desc}</div>
                  </div>
                  {connected === true && (
                    <span className="act ok" title="Холбогдсон">
                      <Icon name="check" />
                    </span>
                  )}
                  {connected === false && (
                    <span className="act">
                      <button aria-label="Google бүртгэл холбох" title="Холбох" onClick={connect}>
                        <Icon name="plus" />
                      </button>
                    </span>
                  )}
                  {connected === null && (
                    <span className="act bad" title="Шалгаж чадсангүй">
                      <Icon name="alert" />
                    </span>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}
        {rows.length === 0 && <p className="no-match">Тохирох холболт олдсонгүй.</p>}
      </div>
    </section>
  );
}

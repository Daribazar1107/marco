// /admin: users, request counts, answer times (STT / LLM / tool / TTS), CSV export.
// The API checks the role too; this page only decides what to show.
import type { Session } from "@supabase/supabase-js";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Cat } from "../components/Icon";
import { api, apiRaw } from "../lib/api";
import { loadConfig, sb } from "../lib/supabase";
import type { Me } from "../lib/types";
import "./admin.css";

// ---------------------------------------------------------------- API shapes
type StageKey = "stt" | "llm" | "tool" | "tts";

interface Stats {
  users: { total: number; new: number; google: number };
  requests: { total: number; errors: number; voice: number; chat: number; confirm: number };
  timing_ms: Record<StageKey | "total" | "total_p95", number | null> & { within_target: number; measured: number };
  targets_ms: Record<StageKey | "total", number>;
  daily: { day: string; requests: number; errors: number }[];
  tools: { tool: string; count: number }[];
}

interface AdminUser {
  id: string;
  email: string;
  role: "admin" | "user";
  created_at: string;
  google: boolean;
  conversations: number;
  requests: number;
  last_active: string | null;
}

interface RequestRow {
  created_at: string;
  email: string;
  kind: string;
  tools: string;
  stt_ms: number | null;
  llm_ms: number | null;
  tool_ms: number | null;
  tts_ms: number | null;
  total_ms: number | null;
  ok: boolean;
  error: string | null;
}

// ---------------------------------------------------------------- names and helpers
const STAGES: { key: StageKey; name: string }[] = [
  { key: "stt", name: "Яриа таних (STT)" },
  { key: "llm", name: "Хэлний загвар (LLM)" },
  { key: "tool", name: "Google API (tool)" },
  { key: "tts", name: "Дуу үүсгэх (TTS)" },
];
const TOOL_NAMES: Record<string, string> = {
  create_calendar_event: "Хуанлид нэмэх",
  list_calendar_events: "Хуанли шалгах",
  search_contacts: "Харилцагч хайх",
  draft_email: "Ноорог үүсгэх",
  send_email: "Имэйл илгээх",
  web_search: "Вэбээс хайх",
  read_webpage: "Вэб хуудас унших",
  calculate: "Тооцоолох",
  open_app: "Апп нээх",
  quit_app: "Апп хаах",
  set_volume: "Дуу тохируулах",
  create_reminder: "Сануулга нэмэх",
  list_reminders: "Сануулга харах",
  complete_reminder: "Сануулга дуусгах",
  list_shortcuts: "Shortcuts харах",
  run_shortcut: "Shortcut ажиллуулах",
};
const KINDS: Record<string, string> = { voice: "Дуу", chat: "Бичиг", confirm: "Баталгаажуулалт" };
const RANGES = [7, 14, 30];

function dur(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "–";
  return ms < 1000 ? ms + " мс" : (ms / 1000).toFixed(1) + " с";
}
const pad = (n: number) => String(n).padStart(2, "0");
function when(iso: string | null): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return pad(d.getMonth() + 1) + "." + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
}
function day(iso: string | null): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return d.getFullYear() + "." + pad(d.getMonth() + 1) + "." + pad(d.getDate());
}
const pct = (part: number, whole: number) => (whole ? Math.round((part / whole) * 100) : 0);

// ---------------------------------------------------------------- page
export default function AdminPage() {
  const [session, setSession] = useState<Session | null>(null);
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [days, setDays] = useState(7);
  const [status, setStatusState] = useState({ text: "", isError: false });
  const [stats, setStats] = useState<Stats | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [requests, setRequests] = useState<RequestRow[]>([]);
  const setStatus = (text: string, isError = false) => setStatusState({ text, isError });

  useEffect(() => {
    document.title = "Марко · Админ";
    loadConfig()
      .then(async () => {
        const { data } = await sb().auth.getSession();
        if (!data.session) {
          window.location.href = "/";
          return;
        }
        setSession(data.session);
        const me = await api<Me>("/api/me");
        setAllowed(me.role === "admin");
      })
      .catch(() => setAllowed(false));
  }, []);

  const loadAll = useCallback(async () => {
    setStatus("Ачаалж байна…");
    try {
      const [s, u, r] = await Promise.all([
        api<Stats>("/api/admin/stats?days=" + days),
        api<AdminUser[]>("/api/admin/users"),
        api<RequestRow[]>("/api/admin/requests?limit=20"),
      ]);
      setStats(s);
      setUsers(u);
      setRequests(r);
      setStatus("");
    } catch (error) {
      setStatus((error as Error).message, true);
    }
  }, [days]);

  useEffect(() => {
    if (allowed) loadAll();
  }, [allowed, loadAll]);

  async function deleteUser(user: AdminUser) {
    if (!confirm(user.email + " хэрэглэгчийг устгах уу? Түүний яриа, Google холболт, хүсэлтийн бүртгэл бүгд устана. Буцаах боломжгүй.")) return;
    try {
      const result = await api<{ login_removed: boolean }>("/api/admin/users/" + user.id, { method: "DELETE" });
      await loadAll();
      setStatus(user.email + " устгагдлаа." + (result.login_removed ? "" : " Нэвтрэх бүртгэлийг Supabase дээрээс устгана уу."));
    } catch (error) {
      setStatus((error as Error).message, true);
    }
  }

  async function downloadCsv(mine: boolean) {
    try {
      const blob = await (await apiRaw("/api/admin/requests.csv" + (mine ? "?mine=true" : ""))).blob();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = mine ? "marco_my_requests.csv" : "marco_requests.csv";
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (error) {
      setStatus((error as Error).message, true);
    }
  }

  return (
    <>
      <header className="top">
        <div className="brand">
          <Cat size={28} />
          Марко
        </div>
        {allowed && <span className="role">Админ</span>}
        <span className="spacer" />
        <span className="who">{session?.user.email}</span>
        <a className="back" href="/">Чат руу буцах</a>
      </header>

      {allowed === false && (
        <section className="notice">
          <h1>Энэ хуудас зөвхөн админд нээлттэй</h1>
          <p>Таны бүртгэл энгийн хэрэглэгчийн эрхтэй байна.</p>
          <a className="back" href="/">Чат руу буцах</a>
        </section>
      )}

      {allowed && (
        <main className="page">
          <div className="head">
            <div>
              <h1>Админ самбар</h1>
              <p>Хэрэглэгчид, хүсэлтийн тоо, хариу өгөх хугацаа</p>
            </div>
            <div className="range" role="group" aria-label="Хугацаа">
              {RANGES.map((n) => (
                <button key={n} aria-pressed={n === days} onClick={() => setDays(n)}>
                  {n} хоног
                </button>
              ))}
            </div>
          </div>
          <div className={"status" + (status.isError ? " error" : "")} role="status">
            {status.text}
          </div>

          {stats && (
            <>
              <div className="lead">
                <Latency stats={stats} />
                <Tiles stats={stats} />
              </div>
              <div className="duo">
                <Daily daily={stats.daily} />
                <Tools tools={stats.tools} />
              </div>
            </>
          )}

          <section className="panel section" aria-labelledby="t-users">
            <div className="bar-row">
              <h2 id="t-users">Хэрэглэгчид</h2>
            </div>
            <div className="scroll-x">
              <table>
                <thead>
                  <tr>
                    <th>Имэйл</th><th>Эрх</th><th>Бүртгүүлсэн</th><th>Google</th>
                    <th className="n">Яриа</th><th className="n">Хүсэлт</th><th>Сүүлд идэвхтэй</th><th />
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <UserRow key={u.id} user={u} myId={session?.user.id} onDelete={deleteUser} />
                  ))}
                  {users.length === 0 && (
                    <tr><td colSpan={8} className="empty-note">Хэрэглэгч алга</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel section" aria-labelledby="t-req">
            <div className="bar-row">
              <h2 id="t-req">Сүүлийн 20 хүсэлт</h2>
              <div className="row">
                <button className="btn" onClick={() => downloadCsv(false)}>Бүх хүсэлт (CSV)</button>
                <button className="btn" onClick={() => downloadCsv(true)}>Миний хүсэлт, бичвэртэй (CSV)</button>
              </div>
            </div>
            <div className="scroll-x">
              <table>
                <thead>
                  <tr>
                    <th>Цаг</th><th>Хэрэглэгч</th><th>Төрөл</th><th>Үйлдэл</th>
                    <th className="n">STT</th><th className="n">LLM</th><th className="n">Tool</th><th className="n">TTS</th>
                    <th className="n">Нийт</th><th>Төлөв</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r, i) => (
                    <tr key={i}>
                      <td className="time">{when(r.created_at)}</td>
                      <td>{r.email}</td>
                      <td>{KINDS[r.kind] || r.kind}</td>
                      <td className="acts">
                        {r.tools ? r.tools.split(",").map((t) => TOOL_NAMES[t] || t).join(", ") : <span className="dim">–</span>}
                      </td>
                      <td className="n">{dur(r.stt_ms)}</td>
                      <td className="n">{dur(r.llm_ms)}</td>
                      <td className="n">{dur(r.tool_ms)}</td>
                      <td className="n">{dur(r.tts_ms)}</td>
                      <td className="n"><b>{dur(r.total_ms)}</b></td>
                      <td>
                        {r.ok ? (
                          <span className="yes">Амжилттай</span>
                        ) : (
                          <span className="err-text" title={r.error ?? ""}>Алдаа: {r.error}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {requests.length === 0 && (
                    <tr><td colSpan={10} className="empty-note">Хүсэлт алга. Чат дээр Маркотой ярихад энд гарна.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </main>
      )}
      <Tooltip />
    </>
  );
}

// ---------------------------------------------------------------- parts
function Latency({ stats }: { stats: Stats }) {
  const t = stats.timing_ms;
  const goal = stats.targets_ms;
  const parts = STAGES.map((s) => ({ ...s, ms: t[s.key] || 0 })).filter((s) => s.ms > 0);
  const sum = parts.reduce((a, s) => a + s.ms, 0);
  const measured = t.measured > 0;

  return (
    <section className="panel" aria-labelledby="t-latency">
      <h2 id="t-latency">Хариу өгөх хугацаа</h2>
      <p className="sub">Амжилттай дуут болон бичгийн хүсэлтийн дундаж. Сүлжээний хугацаа ороогүй.</p>
      <div className="hero">
        {measured && t.total !== null ? (
          <>
            <span className="num">{(t.total / 1000).toFixed(1)}</span>
            <span className="unit">с</span>
            <span className="note">
              95% нь <b>{dur(t.total_p95)}</b>-д багтсан. 5 секундийн зорилтод {t.within_target}/{t.measured} (
              {pct(t.within_target, t.measured)}%) хүсэлт хүрсэн.
            </span>
          </>
        ) : (
          <span className="note">Энэ хугацаанд амжилттай хүсэлт алга.</span>
        )}
      </div>
      <div
        className="seg"
        role="img"
        aria-label={"Хугацааны задаргаа: " + parts.map((s) => s.name + " " + dur(s.ms)).join(", ")}
      >
        {measured && parts.length > 0 ? (
          parts.map((s) => (
            <SegBlock key={s.key} stage={s.key} ms={s.ms} tip={s.name + "\n" + dur(s.ms) + " (" + pct(s.ms, sum) + "%)"} />
          ))
        ) : (
          <div className="empty">Өгөгдөл алга</div>
        )}
      </div>
      <div className="legend">
        {measured &&
          parts.map((s) => (
            <span key={s.key}>
              <i style={{ background: "var(--s-" + s.key + ")" }} />
              {s.name}
            </span>
          ))}
      </div>
      <table>
        <thead>
          <tr><th>Үе шат</th><th className="n">Дундаж</th><th className="n">Зорилт</th><th className="n">Биелэлт</th></tr>
        </thead>
        <tbody>
          {STAGES.map((s) => (
            <StageRow key={s.key} name={s.name} stage={s.key} ms={measured ? t[s.key] : null} goal={goal[s.key]} />
          ))}
          <StageRow name="Нийт" ms={measured ? t.total : null} goal={goal.total} total />
        </tbody>
      </table>
    </section>
  );
}

/** One coloured block of the time bar. Hides its label when the block is too narrow. */
function SegBlock({ stage, ms, tip }: { stage: StageKey; ms: number; tip: string }) {
  const blockRef = useRef<HTMLDivElement>(null);
  const labelRef = useRef<HTMLSpanElement>(null);
  const [fits, setFits] = useState(true);
  useLayoutEffect(() => {
    const block = blockRef.current;
    const label = labelRef.current;
    if (block && label) setFits(label.offsetWidth <= block.clientWidth - 12);
  }, [ms]);
  return (
    <div
      ref={blockRef}
      tabIndex={0}
      data-tip={tip}
      style={{ flex: ms, background: "var(--s-" + stage + ")", color: "var(--s-" + stage + "-ink)" }}
    >
      <span ref={labelRef} hidden={!fits}>
        {dur(ms)}
      </span>
    </div>
  );
}

function StageRow({ name, stage, ms, goal, total }: { name: string; stage?: StageKey; ms: number | null; goal: number; total?: boolean }) {
  const met =
    ms === null ? <span className="dim">–</span> : ms <= goal ? <span className="yes">Хангасан</span> : <span className="no">Хэтэрсэн</span>;
  return (
    <tr>
      <td>
        {total ? (
          <b>{name}</b>
        ) : (
          <>
            <span className="swatch" style={{ background: "var(--s-" + stage + ")" }} />
            {name}
          </>
        )}
      </td>
      <td className="n">{dur(ms)}</td>
      <td className="n">≤ {dur(goal)}</td>
      <td className="n">{met}</td>
    </tr>
  );
}

function Tiles({ stats }: { stats: Stats }) {
  const u = stats.users;
  const r = stats.requests;
  return (
    <div className="tiles">
      <section className="panel tile">
        <div className="label">Хэрэглэгч</div>
        <div className="value">{u.total}</div>
        <div className="detail">{u.google} нь Google холбосон, {u.new} шинэ</div>
      </section>
      <section className="panel tile">
        <div className="label">Хүсэлт</div>
        <div className="value">{r.total}</div>
        <div className="detail">{r.voice} дуут, {r.chat} бичгийн, {r.confirm} баталгаажуулалт</div>
      </section>
      <section className="panel tile">
        <div className="label">Алдаатай хүсэлт</div>
        <div className="value">{pct(r.errors, r.total)}%</div>
        <div className="detail">{r.errors} хүсэлт алдаатай дууссан</div>
      </section>
    </div>
  );
}

function niceStep(max: number): number {
  const raw = Math.max(max, 1) / 3;
  const power = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
}

function Daily({ daily }: { daily: Stats["daily"] }) {
  const max = Math.max(...daily.map((d) => d.requests), 0);
  const step = niceStep(max);
  const top = Math.max(step * Math.ceil(max / step), step);
  const lines: number[] = [];
  for (let v = 0; v <= top; v += step) lines.push(v);
  const every = daily.length > 14 ? 5 : daily.length > 7 ? 2 : 1;

  return (
    <section className="panel" aria-labelledby="t-daily">
      <h2 id="t-daily">Өдөр бүрийн хүсэлт</h2>
      <p className="sub">Дуут, бичгийн болон баталгаажуулах хүсэлт нийлээд</p>
      <div className="cols">
        {lines.map((v) => (
          <div key={v} className="gridline" style={{ bottom: (v / top) * 100 + "%" }}>
            <span>{v}</span>
          </div>
        ))}
        <div className="bars">
          {daily.map((d) => {
            const label = day(d.day) + "\n" + d.requests + " хүсэлт" + (d.errors ? ", " + d.errors + " алдаатай" : "");
            const height = d.requests ? Math.max((d.requests / top) * 100, 1) : 0;
            return (
              <div key={d.day} className="slot" tabIndex={0} data-tip={label} aria-label={label.replace("\n", ": ")}>
                {height > 0 && <div className="bar" style={{ height: height + "%" }} />}
              </div>
            );
          })}
        </div>
      </div>
      <div className="days">
        {daily.map((d, i) => {
          const dt = new Date(d.day + "T00:00:00");
          const show = (daily.length - 1 - i) % every === 0;
          return <span key={d.day}>{show ? pad(dt.getMonth() + 1) + "." + pad(dt.getDate()) : ""}</span>;
        })}
      </div>
    </section>
  );
}

function Tools({ tools }: { tools: Stats["tools"] }) {
  const max = Math.max(...tools.map((t) => t.count), 1);
  return (
    <section className="panel" aria-labelledby="t-tools">
      <h2 id="t-tools">Агентын үйлдлүүд</h2>
      <p className="sub">Аль функцийг хэдэн удаа дуудсан</p>
      <div className="tools-list">
        {tools.length === 0 && (
          <p className="empty-note" style={{ gridColumn: "1 / -1" }}>Үйлдэл дуудагдаагүй байна.</p>
        )}
        {tools.map((t) => (
          <ToolLine key={t.tool} name={TOOL_NAMES[t.tool] || t.tool} count={t.count} max={max} />
        ))}
      </div>
    </section>
  );
}

function ToolLine({ name, count, max }: { name: string; count: number; max: number }) {
  return (
    <>
      <span>{name}</span>
      <div className="track">
        <div className="fill" style={{ width: (count / max) * 100 + "%" }} />
      </div>
      <span className="n">{count}</span>
    </>
  );
}

function UserRow({ user, myId, onDelete }: { user: AdminUser; myId?: string; onDelete: (u: AdminUser) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const canDelete = user.id !== myId && user.role !== "admin";
  return (
    <tr>
      <td>{user.email}</td>
      <td>{user.role === "admin" ? <span className="badge">Админ</span> : "Хэрэглэгч"}</td>
      <td>{day(user.created_at)}</td>
      <td>{user.google ? <span className="yes">Холбосон</span> : <span className="dim">Үгүй</span>}</td>
      <td className="n">{user.conversations}</td>
      <td className="n">{user.requests}</td>
      <td>{when(user.last_active)}</td>
      <td className="n">
        {canDelete && (
          <button
            className="btn danger"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              await onDelete(user);
              setBusy(false);
            }}
          >
            Устгах
          </button>
        )}
      </td>
    </tr>
  );
}

/** Small dark label for anything with data-tip (time bar blocks, day columns). */
function Tooltip() {
  const [tip, setTip] = useState<{ text: string; left: number; top: number } | null>(null);
  useEffect(() => {
    const show = (event: Event) => {
      const target = (event.target as HTMLElement).closest<HTMLElement>("[data-tip]");
      if (!target) return;
      const rect = target.getBoundingClientRect();
      setTip({ text: target.dataset.tip || "", left: rect.left + rect.width / 2, top: rect.top });
    };
    const hide = (event: Event) => {
      if ((event.target as HTMLElement).closest("[data-tip]")) setTip(null);
    };
    for (const type of ["mouseover", "focusin"]) document.addEventListener(type, show);
    for (const type of ["mouseout", "focusout"]) document.addEventListener(type, hide);
    return () => {
      for (const type of ["mouseover", "focusin"]) document.removeEventListener(type, show);
      for (const type of ["mouseout", "focusout"]) document.removeEventListener(type, hide);
    };
  }, []);
  if (!tip) return null;
  return (
    <div className="tip" style={{ left: tip.left, top: tip.top }}>
      {tip.text}
    </div>
  );
}

// Тохиргоо: theme, Marco's voice, Миний тухай, history, account.
import { useState, type FormEvent } from "react";
import { Cat, Icon } from "../components/Icon";
import { api, apiRaw } from "../lib/api";
import { VOICE_IDS, voiceParts, type Gender, type Prefs, type Provider, type Theme } from "../lib/prefs";
import { loginError, sb } from "../lib/supabase";
import type { Role } from "../lib/types";
import { micError } from "../lib/micError";

interface Props {
  email: string;
  role: Role;
  prefs: Prefs;
  setPrefs: (change: Partial<Prefs>) => void;
  playBlob: (blob: Blob) => void;
  onEditAbout: () => void;
  onDeletedAll: () => void;
  onOpenNav: () => void;
}

/** A row of buttons where one is pressed (Систем | Цайвар | Харанхуй) */
function Seg<T extends string>({ label, value, options, onPick }: {
  label: string;
  value: T;
  options: [T, string][];
  onPick: (value: T) => void;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} aria-pressed={key === value} onClick={() => onPick(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export default function Settings({ email, role, prefs, setPrefs, playBlob, onEditAbout, onDeletedAll, onOpenNav }: Props) {
  const [status, setStatusState] = useState({ text: "", isError: false });
  const [pwOpen, setPwOpen] = useState(false);
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [pwMsg, setPwMsg] = useState({ text: "", isError: false });
  const [pwBusy, setPwBusy] = useState(false);
  const [wakeWords, setWakeWords] = useState(prefs.wakeWords);
  const setStatus = (text: string, isError = false) => setStatusState({ text, isError });
  const voice = voiceParts(prefs.voice);

  // Pick a voice, then play a short sample with it
  async function pickVoice(change: { provider?: Provider; gender?: Gender }) {
    const next = { ...voice, ...change };
    const id = VOICE_IDS[next.provider][next.gender];
    setPrefs({ voice: id });
    setStatus("");
    try {
      const response = await apiRaw("/tts", { method: "POST", json: { text: "Сайн байна уу, би Марко байна.", voice: id } });
      playBlob(await response.blob());
    } catch (error) {
      const message = (error as Error).message;
      setStatus(
        /invalid api token/i.test(message)
          ? "Чимэгэ-ийн токен дуу үүсгэх эрхгүй байна. Хариуг Microsoft-ын хоолойгоор уншина."
          : message || "Жишээ дууг тоглуулж чадсангүй.",
        true,
      );
    }
  }

  // Turning the wake word on: ask for the microphone now (a click), not later on the chat page
  async function toggleWake() {
    if (prefs.wakeEnabled) return setPrefs({ wakeEnabled: false });
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((track) => track.stop());
      setPrefs({ wakeEnabled: true });
      setStatus("Чатын хуудсан дээр «" + (prefs.wakeWords.split(",")[0].trim() || "Hey Marco") + "» гэж дуудахад Марко сонсоно.");
    } catch (error) {
      setStatus(micError(error), true);
    }
  }

  function saveWakeWords() {
    const clean = wakeWords.split(",").map((w) => w.trim()).filter(Boolean).slice(0, 5).join(", ") || "Hey Marco";
    setWakeWords(clean);
    if (clean !== prefs.wakeWords) {
      setPrefs({ wakeWords: clean });
      setStatus("Дуудах үг хадгалагдлаа.");
    }
  }

  async function deleteAll() {
    if (!confirm("Бүх яриаг устгах уу? Буцаах боломжгүй.")) return;
    try {
      const { deleted } = await api<{ deleted: number }>("/api/conversations", { method: "DELETE" });
      onDeletedAll();
      setStatus(deleted + " яриа устгагдлаа.");
    } catch (error) {
      setStatus((error as Error).message, true);
    }
  }

  function closePw() {
    setPwOpen(false);
    setPw("");
    setPw2("");
  }

  async function changePassword(event: FormEvent) {
    event.preventDefault();
    if (pw.length < 6) return setPwMsg({ text: "Дор хаяж 6 тэмдэгт", isError: true });
    if (pw !== pw2) return setPwMsg({ text: "Хоёр нууц үг таарахгүй байна", isError: true });
    setPwBusy(true);
    const { error } = await sb().auth.updateUser({ password: pw });
    setPwBusy(false);
    if (error) return setPwMsg({ text: loginError(error.message), isError: true });
    closePw();
    setPwMsg({ text: "Солигдлоо", isError: false });
  }

  return (
    <section className="page view" aria-labelledby="setTitle">
      <div className="topbar">
        <button className="openNav" aria-label="Цэс" onClick={onOpenNav}>
          <Icon name="menu" />
        </button>
        <span className="brand">
          <Cat size={24} />
          Марко
        </span>
      </div>
      <div className="page-inner">
        <h1 id="setTitle">Тохиргоо</h1>
        <p className={"page-status" + (status.isError ? " error" : "")} role="status">
          {status.text}
        </p>

        <div className="group">
          <h2>Ерөнхий</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name">Харагдах байдал</div></div>
              <Seg<Theme>
                label="Харагдах байдал"
                value={prefs.theme}
                options={[["system", "Систем"], ["light", "Цайвар"], ["dark", "Харанхуй"]]}
                onPick={(theme) => setPrefs({ theme })}
              />
            </div>
          </div>
        </div>

        <div className="group">
          <h2>Дуу</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name">Дуу үүсгэгч</div></div>
              <Seg<Provider>
                label="Дуу үүсгэгч"
                value={voice.provider}
                options={[["microsoft", "Microsoft"], ["chimege", "Чимэгэ"]]}
                onPick={(provider) => pickVoice({ provider })}
              />
            </div>
            <div className="line">
              <div className="txt"><div className="name">Маркогийн хоолой</div></div>
              <Seg<Gender>
                label="Маркогийн хоолой"
                value={voice.gender}
                options={[["male", "Эрэгтэй"], ["female", "Эмэгтэй"]]}
                onPick={(gender) => pickVoice({ gender })}
              />
            </div>
            <div className="line">
              <div className="txt"><div className="name" id="autoplayLabel">Хариуг автоматаар уншуулах</div></div>
              <button
                className="switch"
                role="switch"
                aria-checked={prefs.autoplay}
                aria-labelledby="autoplayLabel"
                onClick={() => setPrefs({ autoplay: !prefs.autoplay })}
              />
            </div>
            <div className="line">
              <div className="txt"><div className="name" id="spaceLabel">Space товчоор ярих</div></div>
              <button
                className="switch"
                role="switch"
                aria-checked={prefs.spaceKey}
                aria-labelledby="spaceLabel"
                onClick={() => setPrefs({ spaceKey: !prefs.spaceKey })}
              />
            </div>
          </div>
        </div>

        <div className="group">
          <h2>Дуудах үг</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name" id="wakeLabel">Дуудахад сонсох</div></div>
              <button
                className="switch"
                role="switch"
                aria-checked={prefs.wakeEnabled}
                aria-labelledby="wakeLabel"
                onClick={toggleWake}
              />
            </div>
            <div className="line">
              <div className="txt"><label className="name" htmlFor="wakeWords">Дуудах үг</label></div>
              <input
                className="text-input wake-input"
                id="wakeWords"
                maxLength={100}
                value={wakeWords}
                onChange={(e) => setWakeWords(e.target.value)}
                onBlur={saveWakeWords}
                onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
              />
            </div>
          </div>
        </div>

        <div className="group">
          <h2>Миний тухай</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name">Маркод өгсөн мэдээлэл</div></div>
              <button className="small-btn" onClick={onEditAbout}>Засах</button>
            </div>
          </div>
        </div>

        <div className="group">
          <h2>Ярианы түүх</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name">Бүх яриаг устгах</div></div>
              <button className="small-btn danger" onClick={deleteAll}>Бүгдийг устгах</button>
            </div>
          </div>
        </div>

        <div className="group">
          <h2>Бүртгэл</h2>
          <div className="card">
            <div className="line">
              <div className="txt"><div className="name">Имэйл</div></div>
              <span className="value">{email}</span>
            </div>
            <div className="line">
              <div className="txt"><div className="name">Эрх</div></div>
              <span className="value">{role === "admin" ? "Админ" : "Хэрэглэгч"}</span>
            </div>
            <div className="line">
              <div className="txt"><div className="name">Нууц үг</div></div>
              <span className={"value" + (pwMsg.isError ? " error" : "")} role="status">{pwMsg.text}</span>
              <button
                className="small-btn"
                onClick={() => {
                  setPwMsg({ text: "", isError: false });
                  setPwOpen(!pwOpen);
                }}
              >
                Солих
              </button>
            </div>
            {pwOpen && (
              <form className="line pw-form" onSubmit={changePassword} noValidate>
                <input
                  className="text-input"
                  type="password"
                  placeholder="Шинэ нууц үг"
                  autoComplete="new-password"
                  aria-label="Шинэ нууц үг"
                  autoFocus
                  value={pw}
                  onChange={(e) => setPw(e.target.value)}
                />
                <input
                  className="text-input"
                  type="password"
                  placeholder="Давтах"
                  autoComplete="new-password"
                  aria-label="Нууц үгээ давтах"
                  value={pw2}
                  onChange={(e) => setPw2(e.target.value)}
                />
                <div className="buttons">
                  <button className="small-btn primary" type="submit" disabled={pwBusy}>Хадгалах</button>
                  <button className="small-btn" type="button" onClick={closePw}>Болих</button>
                </div>
              </form>
            )}
            {role === "admin" && (
              <div className="line">
                <div className="txt"><div className="name">Админ самбар</div></div>
                <a className="small-btn" href="/admin">Нээх</a>
              </div>
            )}
            <div className="line">
              <div className="txt"><div className="name">Гарах</div></div>
              <button className="small-btn" onClick={() => sb().auth.signOut()}>Гарах</button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

// "Танилцъя": 3 steps on first login (and from Тохиргоо → Миний тухай → Засах).
// Step 1 only offers what Marco's tools can really do.
import type { Session } from "@supabase/supabase-js";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Cat, Icon, type IconName } from "../components/Icon";
import { api } from "../lib/api";
import type { About, Interest, JobRole } from "../lib/types";

const INTERESTS: { value: Interest; label: string; icon: IconName; tile: string }[] = [
  { value: "calendar", label: "Хуанли", icon: "calendar", tile: "cal" },
  { value: "email", label: "Имэйл", icon: "mail", tile: "mail" },
  { value: "contacts", label: "Харилцагч", icon: "user", tile: "people" },
];

const ROLES: { value: JobRole; label: string }[] = [
  { value: "student", label: "Оюутан" },
  { value: "teacher", label: "Багш" },
  { value: "engineer", label: "Инженер / IT" },
  { value: "manager", label: "Менежер" },
  { value: "sales", label: "Борлуулалт" },
  { value: "health", label: "Эрүүл мэнд" },
  { value: "finance", label: "Санхүү" },
  { value: "freelancer", label: "Бие даасан" },
  { value: "other", label: "Бусад" },
];

interface Props {
  first: boolean; // true = first login (skip saves empty answers), false = opened from Тохиргоо
  session: Session;
  onDone: (about: About | null) => void; // null = closed without saving
}

/** Click to select, click again to unselect. */
function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

export default function Onboarding({ first, session, onDone }: Props) {
  const [step, setStep] = useState(0);
  const [interests, setInterests] = useState<Interest[]>([]);
  const [roles, setRoles] = useState<JobRole[]>([]);
  const [name, setName] = useState("");
  const [people, setPeople] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const rootRef = useRef<HTMLElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  // Load earlier answers. Signed in with Google? Suggest the name from the Google account.
  useEffect(() => {
    api<About>("/api/about")
      .then((about) => {
        setInterests(about.interests);
        setRoles(about.roles);
        setPeople(about.people);
        const meta = session.user.user_metadata as { full_name?: string; name?: string };
        setName(about.call_name || (first ? (meta.full_name || meta.name || "").split(" ")[0] : ""));
      })
      .catch(() => {});
  }, [first, session]);

  useEffect(() => {
    rootRef.current?.scrollTo(0, 0);
    if (step === 2) nameRef.current?.focus();
  }, [step]);

  async function save(withAnswers: boolean) {
    setBusy(true);
    setError("");
    try {
      const body = withAnswers ? { call_name: name.trim(), roles, interests, people: people.trim() } : {};
      onDone(await api<About>("/api/about", { method: "PUT", json: body }));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  function finish(event: FormEvent) {
    event.preventDefault();
    save(true);
  }

  const back = (
    <button className="link" type="button" onClick={() => setStep(step - 1)}>
      Буцах
    </button>
  );

  return (
    <section className="onboard" ref={rootRef}>
      <div className="ob-top">
        <span className="brand">
          <Cat size={30} />
          Марко
        </span>
        <button
          className="link"
          type="button"
          disabled={busy}
          onClick={() => (first ? save(false) : onDone(null))} // skip = don't ask again
        >
          {first ? "Алгасах" : "Болих"}
        </button>
      </div>

      {step === 0 && (
        <div className="ob-step">
          <h1>Би Марко! Юунд туслах вэ?</h1>
          <div className="ob-cards" role="group" aria-label="Юунд туслах вэ?">
            {INTERESTS.map((item) => (
              <button
                key={item.value}
                className="ob-card"
                type="button"
                aria-pressed={interests.includes(item.value)}
                onClick={() => setInterests(toggle(interests, item.value))}
              >
                <span className="tick">
                  <Icon name="tick" />
                </span>
                <span className={"tile " + item.tile}>
                  <Icon name={item.icon} />
                </span>
                {item.label}
              </button>
            ))}
          </div>
          <div className="ob-actions">
            <button className="ob-next" type="button" disabled={interests.length === 0} onClick={() => setStep(1)}>
              Үргэлжлүүлэх <Icon name="arrow" />
            </button>
          </div>
        </div>
      )}

      {step === 1 && (
        <div className="ob-step">
          <h1>Таны туршлагыг тохируулъя</h1>
          <span className="ob-q" id="obRoleQ">
            Та юу хийдэг вэ?
          </span>
          <div className="ob-chips" role="group" aria-labelledby="obRoleQ">
            {ROLES.map((item) => (
              <button
                key={item.value}
                className="ob-chip"
                type="button"
                aria-pressed={roles.includes(item.value)}
                onClick={() => setRoles(toggle(roles, item.value))}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="ob-actions">
            <button className="ob-next" type="button" disabled={roles.length === 0} onClick={() => setStep(2)}>
              Үргэлжлүүлэх <Icon name="arrow" />
            </button>
            {back}
          </div>
        </div>
      )}

      {step === 2 && (
        <form className="ob-step" onSubmit={finish} noValidate>
          <h1>Сүүлийн алхам</h1>
          <div className="ob-fields">
            <label className="ob-q" htmlFor="obName">
              Таныг юу гэж дуудах вэ?
            </label>
            <input
              ref={nameRef}
              className="ob-input"
              id="obName"
              maxLength={50}
              autoComplete="given-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <label className="ob-q" htmlFor="obPeople">
              Ойр харьцдаг хүмүүс
            </label>
            <textarea
              className="ob-input"
              id="obPeople"
              rows={3}
              maxLength={500}
              placeholder="Жишээ нь: Амгалан — удирдагч багш"
              value={people}
              onChange={(e) => setPeople(e.target.value)}
            />
          </div>
          <p className="ob-error" role="status">
            {error}
          </p>
          <div className="ob-actions">
            <button className="ob-next" type="submit" disabled={busy}>
              Дуусгах <Icon name="arrow" />
            </button>
            {back}
          </div>
        </form>
      )}
    </section>
  );
}

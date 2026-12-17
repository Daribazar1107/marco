// Login / sign up with email + password, Google login, forgot password, new password.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Icon } from "../components/Icon";
import { loadConfig, loginError, sb } from "../lib/supabase";

type Step = "email" | "password" | "check" | "newpw";
type Mode = "login" | "signup";

interface Props {
  googleLogin: boolean;
  recovering: boolean; // came back from a "reset password" email
  firstError: string; // e.g. an expired email link
  onRecovered: () => void;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function Login({ googleLogin, recovering, firstError, onRecovered }: Props) {
  const [step, setStep] = useState<Step>(recovering ? "newpw" : "email");
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPw, setNewPw] = useState("");
  const [newPw2, setNewPw2] = useState("");
  const [checkWhat, setCheckWhat] = useState("баталгаажуулах");
  const [message, setMessage] = useState({ text: firstError, isError: true });
  const [busy, setBusy] = useState(false);
  const [googleIconFailed, setGoogleIconFailed] = useState(false);
  const focusRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (recovering) setStep("newpw");
  }, [recovering]);

  useEffect(() => {
    focusRef.current?.focus();
  }, [step]);

  const say = (text: string, isError = true) => setMessage({ text, isError });

  function go(next: Step) {
    setStep(next);
    say("");
  }

  function submitEmail(event: FormEvent) {
    event.preventDefault();
    const value = email.trim();
    if (!EMAIL_RE.test(value)) return say("Зөв имэйл хаяг оруулна уу.");
    setEmail(value);
    setPassword("");
    setMode("login");
    go("password");
  }

  async function submitPassword(event: FormEvent) {
    event.preventDefault();
    if (password.length < 6) return say("Нууц үг дор хаяж 6 тэмдэгттэй байна.");
    setBusy(true);
    say("");
    try {
      if (mode === "login") {
        const { error } = await sb().auth.signInWithPassword({ email, password });
        if (error) say(loginError(error.message));
      } else {
        const { data, error } = await sb().auth.signUp({ email, password });
        if (error) {
          say(loginError(error.message));
        } else if (data.user?.identities?.length === 0) {
          setMode("login");
          say("Энэ имэйлээр бүртгэл байна. Нууц үгээ оруулж нэвтэрнэ үү.");
        } else if (!data.session) {
          setCheckWhat("баталгаажуулах");
          go("check");
        }
      }
    } catch {
      say("Сервертэй холбогдож чадсангүй. Дахин оролдоно уу.");
    }
    setBusy(false);
  }

  async function forgotPassword() {
    setBusy(true);
    const { error } = await sb().auth.resetPasswordForEmail(email, { redirectTo: window.location.origin + "/" });
    setBusy(false);
    if (error) return say(loginError(error.message));
    setCheckWhat("нууц үг сэргээх");
    go("check");
  }

  async function submitNewPassword(event: FormEvent) {
    event.preventDefault();
    if (newPw.length < 6) return say("Нууц үг дор хаяж 6 тэмдэгттэй байна.");
    if (newPw !== newPw2) return say("Хоёр нууц үг таарахгүй байна.");
    setBusy(true);
    const { error } = await sb().auth.updateUser({ password: newPw });
    setBusy(false);
    if (error) return say(loginError(error.message));
    onRecovered();
  }

  async function googleSignIn() {
    // If Google is not switched on in Supabase, the redirect ends on a bare JSON error page, so check first
    try {
      const config = await loadConfig();
      const res = await fetch(config.supabase_url + "/auth/v1/settings", { headers: { apikey: config.supabase_anon_key } });
      const settings = (await res.json()) as { external?: { google?: boolean } };
      if (settings.external && !settings.external.google) {
        console.warn("Supabase → Authentication → Sign In / Providers → Google-ийг асаана уу.");
        return say("Google-ээр нэвтрэх одоогоор идэвхжээгүй байна. Имэйлээр нэвтэрнэ үү.");
      }
    } catch {
      // could not ask: try the redirect anyway
    }
    const { error } = await sb().auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin + "/" },
    });
    if (error) say(loginError(error.message));
  }

  const login = mode === "login";

  return (
    <section className="login">
      <div className="auth">
        <div className="auth-mark">
          <img className="cat" src="/static/img/marco-cat.png" width={68} height={68} alt="Марко" />
        </div>

        {step === "email" && (
          <form className="auth-step" onSubmit={submitEmail} noValidate>
            <h1>Нэвтрэх эсвэл бүртгүүлэх</h1>
            {googleLogin && (
              <div className="auth-step">
                <button type="button" className="auth-btn" onClick={googleSignIn}>
                  <span className={"g-logo" + (googleIconFailed ? " failed" : "")}>
                    <img
                      src="https://www.gstatic.com/firebasejs/ui/2.0.0/images/auth/google.svg"
                      alt=""
                      width={18}
                      height={18}
                      onError={() => setGoogleIconFailed(true)}
                    />
                    <Icon name="google" />
                  </span>
                  Google-ээр үргэлжлүүлэх
                </button>
                <div className="or">эсвэл</div>
              </div>
            )}
            <input
              ref={focusRef}
              className="auth-input"
              type="email"
              placeholder="Имэйл хаяг"
              autoComplete="email"
              aria-label="Имэйл хаяг"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <button className="auth-btn dark" type="submit">Үргэлжлүүлэх</button>
          </form>
        )}

        {step === "password" && (
          <form className="auth-step" onSubmit={submitPassword} noValidate>
            <h1>{login ? "Нууц үгээ оруулна уу" : "Бүртгэл үүсгэх"}</h1>
            <div className="auth-input locked">
              <span>{email}</span>
              <button type="button" className="link" onClick={() => go("email")}>Засах</button>
            </div>
            <input
              ref={focusRef}
              className="auth-input"
              type="password"
              placeholder={login ? "Нууц үг" : "Нууц үг, 6-аас дээш тэмдэгт"}
              autoComplete={login ? "current-password" : "new-password"}
              aria-label="Нууц үг"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {login && (
              <p className="auth-forgot">
                <button type="button" className="link" onClick={forgotPassword} disabled={busy}>
                  Нууц үгээ мартсан уу?
                </button>
              </p>
            )}
            <button className="auth-btn dark" type="submit" disabled={busy}>
              {login ? "Нэвтрэх" : "Бүртгүүлэх"}
            </button>
            <p className="auth-switch">
              <span>{login ? "Бүртгэлгүй юу?" : "Бүртгэлтэй юу?"}</span>{" "}
              <button
                type="button"
                className="link"
                onClick={() => {
                  setMode(login ? "signup" : "login");
                  say("");
                  focusRef.current?.focus();
                }}
              >
                {login ? "Бүртгүүлэх" : "Нэвтрэх"}
              </button>
            </p>
          </form>
        )}

        {step === "check" && (
          <div className="auth-step">
            <h1>Имэйлээ шалгана уу</h1>
            <p className="auth-msg">
              <b>{email}</b> хаяг руу {checkWhat} холбоос илгээлээ.
            </p>
            <button
              className="auth-btn"
              type="button"
              onClick={() => {
                setMode("login");
                go("password");
              }}
            >
              Нэвтрэх
            </button>
          </div>
        )}

        {step === "newpw" && (
          <form className="auth-step" onSubmit={submitNewPassword} noValidate>
            <h1>Шинэ нууц үг</h1>
            <input
              ref={focusRef}
              className="auth-input"
              type="password"
              placeholder="Шинэ нууц үг"
              autoComplete="new-password"
              aria-label="Шинэ нууц үг"
              value={newPw}
              onChange={(e) => setNewPw(e.target.value)}
            />
            <input
              className="auth-input"
              type="password"
              placeholder="Нууц үгээ давтана уу"
              autoComplete="new-password"
              aria-label="Нууц үгээ давтана уу"
              value={newPw2}
              onChange={(e) => setNewPw2(e.target.value)}
            />
            <button className="auth-btn dark" type="submit" disabled={busy}>Хадгалах</button>
          </form>
        )}

        <p className={"auth-error" + (message.isError ? "" : " info")} role="status">
          {message.text}
        </p>
      </div>
    </section>
  );
}

// Marco: decides what to show. Login -> (first time) Танилцъя steps -> chat.
import type { Session } from "@supabase/supabase-js";
import { useEffect, useState } from "react";
import { IconSprite } from "./components/Icon";
import { api } from "./lib/api";
import { loadConfig, sb } from "./lib/supabase";
import type { About, AppConfig, Me } from "./lib/types";
import Login from "./pages/Login";
import Onboarding from "./pages/Onboarding";
import Shell from "./pages/Shell";
import "./styles.css";

// A password-reset, email or Google sign-in link brings the user back with info in the URL
const hashInfo = new URLSearchParams(window.location.hash.slice(1));
const queryInfo = new URLSearchParams(window.location.search);
const fromUrl = (key: string) => hashInfo.get(key) || queryInfo.get(key) || "";

function linkErrorFromUrl(): string {
  // Supabase also sends error=access_denied for expired email links, so check the code first
  const code = fromUrl("error_code");
  if (code === "otp_expired") return "Холбоосын хугацаа дууссан байна. Дахин илгээнэ үү.";
  if (fromUrl("error") === "access_denied") return "Google-ээр нэвтрэхийг цуцаллаа.";
  if (code || fromUrl("error")) return "Холбоос ажилласангүй. Дахин оролдоно уу.";
  return "";
}

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [fatal, setFatal] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [recovering, setRecovering] = useState(hashInfo.get("type") === "recovery");
  const [linkError] = useState(linkErrorFromUrl);
  const [me, setMe] = useState<Me | null>(null);
  const [onboarding, setOnboarding] = useState<"first" | "edit" | null>(null);

  // 1. Read /api/config, start Supabase, follow login changes
  useEffect(() => {
    let unsubscribe = () => {};
    loadConfig()
      .then(async (cfg) => {
        setConfig(cfg);
        const { data } = await sb().auth.getSession();
        setSession(data.session);
        setReady(true);
        const { data: listener } = sb().auth.onAuthStateChange((event, newSession) => {
          if (event === "PASSWORD_RECOVERY") setRecovering(true);
          // Only re-render when the user changes (token refreshes also fire this)
          setSession((old) => (old?.user.id === newSession?.user.id ? old : newSession));
        });
        unsubscribe = () => listener.subscription.unsubscribe();
        if (linkErrorFromUrl()) window.history.replaceState(null, "", window.location.pathname);
      })
      .catch((error: Error) => setFatal(error.message));
    return () => unsubscribe();
  }, []);

  // 2. Logged in: who am I? First time -> show the Танилцъя steps
  const userId = session?.user.id;
  useEffect(() => {
    setMe(null);
    setOnboarding(null);
    if (!userId || recovering) return;
    api<Me>("/api/me")
      .then((data) => {
        setMe(data);
        if (!data.onboarded) setOnboarding("first");
      })
      .catch(() => setMe({ id: userId, email: "", role: "user", call_name: "", interests: [], onboarded: true }));
  }, [userId, recovering]);

  function aboutSaved(about: About | null) {
    if (about) setMe((old) => (old ? { ...old, call_name: about.call_name, interests: about.interests } : old));
    setOnboarding(null);
  }

  if (fatal) return <p style={{ padding: 40 }}>{fatal}</p>;
  if (!ready || !config) return null;

  return (
    <>
      <IconSprite />
      {!session || recovering ? (
        <Login
          googleLogin={config.google_login}
          recovering={recovering && !!session}
          firstError={linkError}
          onRecovered={() => {
            setRecovering(false);
            window.history.replaceState(null, "", window.location.pathname);
          }}
        />
      ) : (
        <>
          <Shell
            key={session.user.id}
            session={session}
            me={me}
            onEditAbout={() => setOnboarding("edit")}
          />
          {onboarding && (
            <Onboarding first={onboarding === "first"} session={session} onDone={aboutSaved} />
          )}
        </>
      )}
    </>
  );
}

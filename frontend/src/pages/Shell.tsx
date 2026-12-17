// The logged-in app: sidebar on the left, then Chat, Холболтууд or Тохиргоо.
import type { Session } from "@supabase/supabase-js";
import { useCallback, useEffect, useState, type MouseEvent } from "react";
import Sidebar from "../components/Sidebar";
import { api } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import type { ConversationItem, Me, View } from "../lib/types";
import { useConversation } from "../lib/useConversation";
import Chat from "./Chat";
import Connections from "./Connections";
import Settings from "./Settings";

interface Props {
  session: Session;
  me: Me | null;
  onEditAbout: () => void;
}

const GOOGLE_RESULTS: Record<string, string> = {
  connected: "Google холбогдлоо. Одоо хуанли, имэйлтэй ажиллаж болно.",
  cancelled: "Google холболтыг цуцаллаа.",
  error: "Google холбогдсонгүй. Дахин оролдоно уу.",
};

export default function Shell({ session, me, onEditAbout }: Props) {
  const [prefs, setPrefs] = usePrefs();
  const [view, setView] = useState<View>("chat");
  const [navOpen, setNavOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [history, setHistory] = useState<ConversationItem[] | null>([]);
  const [googleConnected, setGoogleConnected] = useState<boolean | null>(null);
  const [connStatus, setConnStatus] = useState({ text: "", isError: false });
  const [focusKey, setFocusKey] = useState(0); // changes -> the message box gets focus

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await api<ConversationItem[]>("/api/conversations"));
    } catch {
      setHistory(null); // shows "could not load"
    }
  }, []);

  const chat = useConversation({ voice: prefs.voice, autoplay: prefs.autoplay, onNewConversation: loadHistory });

  const checkGoogle = useCallback(async () => {
    try {
      setGoogleConnected((await api<{ connected: boolean }>("/api/google/status")).connected);
    } catch {
      setGoogleConnected(null);
    }
  }, []);

  useEffect(() => {
    loadHistory();
    checkGoogle();
    // Back from Google's consent page: /?google=connected
    const result = new URLSearchParams(window.location.search).get("google");
    if (result) {
      window.history.replaceState(null, "", "/");
      setView("connections");
      setConnStatus({ text: GOOGLE_RESULTS[result] || "", isError: result !== "connected" });
    }
  }, [loadHistory, checkGoogle]);

  function show(next: View) {
    setView(next);
    setNavOpen(false);
    setConnStatus({ text: "", isError: false });
    if (next === "connections") checkGoogle();
  }

  function newChat() {
    chat.clear();
    show("chat");
    setFocusKey((n) => n + 1);
  }

  async function openConversation(id: number) {
    try {
      await chat.open(id);
      show("chat");
    } catch (error) {
      chat.setStatus((error as Error).message, true);
    }
  }

  async function deleteConversation(item: ConversationItem) {
    if (!confirm("«" + item.title + "» яриаг устгах уу? Буцаах боломжгүй.")) return;
    try {
      await api("/api/conversations/" + item.id, { method: "DELETE" });
      if (item.id === chat.conversationId) newChat();
      loadHistory();
    } catch (error) {
      chat.setStatus((error as Error).message, true);
    }
  }

  // mobile: a tap outside the open sidebar closes it
  function closeNavOnOutsideClick(event: MouseEvent) {
    const target = event.target as HTMLElement;
    if (navOpen && !target.closest(".sidebar") && !target.closest(".openNav")) setNavOpen(false);
  }

  const email = session.user.email || "";
  const classes = ["app", collapsed && "collapsed", navOpen && "nav-open"].filter(Boolean).join(" ");

  return (
    <div className={classes} onClick={closeNavOnOutsideClick}>
      <Sidebar
        email={email}
        role={me?.role ?? "user"}
        view={view}
        conversationId={chat.conversationId}
        history={history}
        onNewChat={newChat}
        onShow={show}
        onOpen={openConversation}
        onDelete={deleteConversation}
        onCollapse={() => setCollapsed(true)}
      />

      {view === "chat" && (
        <Chat
          chat={chat}
          prefs={prefs}
          name={me?.call_name ?? ""}
          interests={me?.interests ?? []}
          googleConnected={googleConnected}
          focusKey={focusKey}
          onOpenNav={() => setNavOpen(true)}
          onExpand={() => setCollapsed(false)}
          onNewChat={newChat}
          onShow={show}
        />
      )}
      {view === "connections" && (
        <Connections
          connected={googleConnected}
          status={connStatus}
          setStatus={(text, isError = false) => setConnStatus({ text, isError })}
          onChanged={checkGoogle}
          onOpenNav={() => setNavOpen(true)}
        />
      )}
      {view === "settings" && (
        <Settings
          email={email}
          role={me?.role ?? "user"}
          prefs={prefs}
          setPrefs={setPrefs}
          playBlob={chat.playBlob}
          onEditAbout={onEditAbout}
          onDeletedAll={() => {
            chat.clear();
            loadHistory();
          }}
          onOpenNav={() => setNavOpen(true)}
        />
      )}
    </div>
  );
}

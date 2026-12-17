// Тохиргоо that is kept in this browser (localStorage), same key as the old page.
import { useCallback, useState } from "react";

export type Theme = "system" | "light" | "dark";

export interface Prefs {
  theme: Theme;
  voice: string; // a key of VOICES in backend/app/voice.py
  autoplay: boolean;
  spaceKey: boolean;
  wakeEnabled: boolean; // listen for the wake word («Hey Marco»)
  wakeWords: string; // "Hey Marco" or several: "Hey Marco, Марко"
  v: number; // version of these settings, see read()
}

const KEY = "marco.prefs";
const DEFAULTS: Prefs = {
  theme: "system",
  voice: "chimege:MALE1v2", // Chimege is the main voice (CHIMEGE_TTS_TOKEN in backend/.env)
  autoplay: true,
  spaceKey: true,
  wakeEnabled: false,
  wakeWords: "Hey Marco",
  v: 3,
};

function read(): Prefs {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "{}") as Partial<Prefs>;
    // v2 (Dec 2026): Chimege became the main voice. A Microsoft voice saved before that
    // moves once to the Chimege voice of the same gender; choosing Microsoft later still sticks.
    if ((saved.v ?? 1) < 2 && saved.voice?.startsWith("mn-MN-")) {
      saved.voice = saved.voice.includes("Yesui") ? "chimege:FEMALE3v2" : "chimege:MALE1v2";
    }
    // v3 (Dec 2026): the wake word became «Hey Marco» (trained model, marco/wakeword).
    // The old default «Марко» moves to it once; a word the user typed in later stays.
    if ((saved.v ?? 1) < 3 && (saved.wakeWords ?? "").trim() === "Марко") {
      saved.wakeWords = "Hey Marco";
    }
    return { ...DEFAULTS, ...saved, v: 3 };
  } catch {
    return DEFAULTS;
  }
}

export function applyTheme(theme: Theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

export function usePrefs() {
  const [prefs, setPrefs] = useState<Prefs>(read);
  const update = useCallback((change: Partial<Prefs>) => {
    setPrefs((old) => {
      const next = { ...old, ...change };
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        // private mode: settings just won't be remembered
      }
      if (change.theme) applyTheme(change.theme);
      return next;
    });
  }, []);
  return [prefs, update] as const;
}

// Same ids as VOICES in backend/app/voice.py
export const VOICE_IDS = {
  microsoft: { male: "mn-MN-BataaNeural", female: "mn-MN-YesuiNeural" },
  chimege: { male: "chimege:MALE1v2", female: "chimege:FEMALE3v2" },
} as const;

export type Provider = keyof typeof VOICE_IDS;
export type Gender = "male" | "female";

export function voiceParts(id: string): { provider: Provider; gender: Gender } {
  for (const provider of Object.keys(VOICE_IDS) as Provider[]) {
    for (const gender of ["male", "female"] as Gender[]) {
      if (VOICE_IDS[provider][gender] === id) return { provider, gender };
    }
  }
  return { provider: "microsoft", gender: "male" };
}

// What Marco says right after «Hey Marco» («Тийм ээ?»), before listening for the command.
// Each answer is made once with the chosen voice (/tts) and kept, so it plays at once
// instead of waiting for speech synthesis every time.
import { apiRaw } from "./api";

const made = new Map<string, Promise<string | null>>(); // "voice|text" -> audio URL (null = failed)

function phrases(name: string): string[] {
  return [name ? `Тийм ээ, ${name}?` : "Тийм ээ?", "Сонсож байна.", "Хэлээрэй."];
}

function load(text: string, voice: string): Promise<string | null> {
  const key = voice + "|" + text;
  let url = made.get(key);
  if (!url) {
    url = apiRaw("/tts", { method: "POST", json: { text, voice } })
      .then(async (response) => URL.createObjectURL(await response.blob()))
      .catch(() => {
        made.delete(key); // try again next time
        return null;
      });
    made.set(key, url);
  }
  return url;
}

/** Make the answers ahead of time (when the wake word is on), so the first one is quick too. */
export function prepareWakeReplies(name: string, voice: string) {
  for (const text of phrases(name)) void load(text, voice);
}

/** One of the answers, ready to play. null = none could be made (then a chime instead). */
export async function wakeReply(name: string, voice: string): Promise<string | null> {
  const all = phrases(name);
  const pick = all[Math.floor(Math.random() * all.length)];
  const url = await load(pick, voice);
  if (url) return url;
  for (const text of all) {
    const other = await load(text, voice);
    if (other) return other;
  }
  return null;
}

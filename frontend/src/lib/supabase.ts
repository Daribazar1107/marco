// Supabase login. The URL and the public anon key come from the backend (/api/config),
// so they live in one place: backend/.env.
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import type { AppConfig } from "./types";

let client: SupabaseClient | null = null;
let config: AppConfig | null = null;

export async function loadConfig(): Promise<AppConfig> {
  if (config) return config;
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error("Сервертэй холбогдож чадсангүй. uvicorn ажиллаж байгаа эсэхийг шалгана уу.");
  config = (await response.json()) as AppConfig;
  if (!config.supabase_anon_key) throw new Error("backend/.env файлд SUPABASE_ANON_KEY нэмнэ үү.");
  client = createClient(config.supabase_url, config.supabase_anon_key);
  return config;
}

/** The Supabase client. Call loadConfig() once before using it. */
export function sb(): SupabaseClient {
  if (!client) throw new Error("loadConfig() was not called");
  return client;
}

/** Turns Supabase's English errors into Mongolian. */
export function loginError(message: string): string {
  if (/invalid login/i.test(message)) return "Имэйл эсвэл нууц үг буруу байна.";
  if (/not confirmed/i.test(message)) return "Имэйлээ баталгаажуулаагүй байна. Ирсэн холбоосыг дарна уу.";
  if (/already registered/i.test(message)) return "Энэ имэйлээр бүртгэл байна. Нэвтэрнэ үү.";
  if (/at least 6/i.test(message)) return "Нууц үг дор хаяж 6 тэмдэгттэй байна.";
  if (/rate limit|too many/i.test(message)) return "Хэт олон оролдлого хийлээ. Түр хүлээгээд дахин оролдоно уу.";
  if (/provider is not enabled/i.test(message)) return "Google-ээр нэвтрэх тохируулагдаагүй байна.";
  if (/different from the old/i.test(message)) return "Шинэ нууц үг хуучнаасаа өөр байх ёстой.";
  if (/reauthenticat/i.test(message)) return "Нууц үг солихын тулд дахин нэвтэрнэ үү.";
  if (/security purposes|after \d+ seconds/i.test(message)) return "Хэт ойрхон хүсэлт илгээлээ. Түр хүлээгээд дахин оролдоно уу.";
  return message;
}

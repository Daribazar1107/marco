// Calls to our FastAPI backend. Every call sends the Supabase login token.
import { sb } from "./supabase";

interface ApiOptions {
  method?: string;
  json?: unknown; // sent as a JSON body
  body?: BodyInit; // e.g. FormData with a recording
}

async function token(): Promise<string> {
  const { data } = await sb().auth.getSession();
  if (!data.session) throw new Error("Нэвтрээгүй байна");
  return data.session.access_token;
}

/** Raw response (for files: audio, CSV). Throws with the server's Mongolian message. */
export async function apiRaw(path: string, options: ApiOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Authorization: "Bearer " + (await token()) };
  let body = options.body;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }
  const response = await fetch(path, { method: options.method ?? "GET", headers, body });
  if (response.status === 401) {
    await sb().auth.signOut();
    throw new Error("Нэвтрэлт дууссан. Дахин нэвтэрнэ үү.");
  }
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as { detail?: unknown };
    const detail = typeof data.detail === "string" ? data.detail : "";
    throw new Error(detail || "Серверийн алдаа " + response.status);
  }
  return response;
}

/** JSON response, typed: api<Me>("/api/me") */
export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const response = await apiRaw(path, options);
  return (await response.json()) as T;
}

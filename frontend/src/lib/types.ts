// Shapes of the JSON that the FastAPI backend sends and receives.

export type Role = "admin" | "user";

/** GET /api/config (public values only) */
export interface AppConfig {
  supabase_url: string;
  supabase_anon_key: string;
  google_login: boolean;
}

/** Step 1 of "Танилцъя": what Marco can help with. Same keys as INTERESTS in backend/app/about_me.py */
export type Interest = "calendar" | "email" | "contacts";

/** Step 2 of "Танилцъя". Same keys as ROLES in backend/app/about_me.py */
export type JobRole =
  | "student"
  | "teacher"
  | "engineer"
  | "manager"
  | "sales"
  | "health"
  | "finance"
  | "freelancer"
  | "other";

/** GET /api/me */
export interface Me {
  id: string;
  email: string;
  role: Role;
  call_name: string;
  interests: Interest[];
  onboarded: boolean;
}

/** GET/PUT /api/about */
export interface About {
  call_name: string;
  roles: JobRole[];
  interests: Interest[];
  people: string;
  onboarded: boolean;
}

/** GET /api/conversations */
export interface ConversationItem {
  id: number;
  title: string;
}

/** GET /api/conversations/{id} */
export interface StoredMessage {
  sender: "user" | "assistant";
  text: string;
}

/** One tool call the agent made (the 🔧 line under an answer) */
export interface ToolStep {
  tool: string;
  args: Record<string, unknown>;
  result: string;
  status: "ok" | "error" | "pending";
}

/** An action that waits for "Илгээх" / "Цуцлах" (send_email) */
export interface PendingAction {
  id: string;
  tool: string; // "send_email", "create_reminder", ...
  summary: string;
  args: { body?: string } & Record<string, unknown>;
}

/** POST /api/chat and POST /api/voice */
export interface AnswerResponse {
  conversation_id: number;
  user_text: string;
  reply_text: string;
  steps: ToolStep[];
  pending_action: PendingAction | null;
  audio_base64: string | null;
}

/** POST /api/confirm */
export interface ConfirmResponse {
  reply_text: string;
  audio_base64: string | null;
}

export type View = "chat" | "connections" | "settings";

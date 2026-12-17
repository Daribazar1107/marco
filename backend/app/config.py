from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The backend folder (the one that holds the .env file)
BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "Marco"
    database_url: str
    supabase_url: str
    # Supabase -> Settings -> API -> "anon public" key. Safe to show in the browser.
    supabase_anon_key: str = ""

    # "Google-ээр үргэлжлүүлэх" on the login page. Turn on only after enabling the
    # Google provider in Supabase (Authentication -> Sign In / Providers -> Google).
    google_login: bool = False

    # Where this server is reachable (used for the Google redirect URL)
    public_url: str = "http://localhost:8000"
    # Where the web page runs. Empty = this server (after "npm run build").
    # While developing with "npm run dev", set FRONTEND_URL=http://localhost:5173
    frontend_url: str = ""
    timezone: str = "Asia/Ulaanbaatar"

    # ---- Speech to text ----
    # "buzzasr" = local Whisper (works now), "chimege" = Chimege API (needs a token)
    stt_provider: str = "buzzasr"
    whisper_model: str = "BuzzASR/mongolian"
    whisper_device: str = "auto"  # auto, mps or cpu
    whisper_beams: int = 5  # 1 = fastest, 5 = more accurate
    chimege_token: str = ""
    chimege_stt_url: str = "https://api.chimege.com/v1.2/transcribe"
    chimege_token_header: str = "Token"

    # ---- «Hey Marco» model (app/wakeword.py, trained with marco/wakeword/train.py) ----
    # When marco/wakeword/hey_marco.npz exists, /api/wake listens for «Hey Marco» on this Mac
    # and uses speech-to-text only for a command said right after it.
    wake_model: str = ""  # another model file; empty = marco/wakeword/hey_marco.npz
    wake_threshold: float = 0  # 0 = the one train.py picked; higher = fewer mistaken wake-ups
    wake_save_clips: bool = False  # save every piece to marco/wakeword/data/live/ (to test / retrain)

    # ---- Text to speech ----
    # Default voice (the user can change it in Тохиргоо):
    #   Microsoft (edge-tts, free): mn-MN-BataaNeural, mn-MN-YesuiNeural
    #   Chimege (paid, token needs text-to-speech): chimege:MALE1v2, chimege:FEMALE3v2
    tts_voice: str = "mn-MN-BataaNeural"
    chimege_tts_url: str = "https://api.chimege.com/v1.2/synthesize"
    chimege_tts_token: str = ""  # empty = use CHIMEGE_TOKEN

    # ---- AI brain (Ollama) ----
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "gemma4:26b"
    agent_max_steps: int = 8  # tool calls in one request, protects from endless loops
    # (contacts -> web search -> read 1-2 pages -> email needs about 5)

    # ---- Web search (app/web.py): free key at ollama.com/settings/keys
    ollama_api_key: str = ""

    # ---- Apps on this Mac (app/mac.py): only this user gets them, empty = nobody
    mac_owner_email: str = ""

    # ---- Google ----
    google_client_file: str = "credentials.json"  # inside the backend folder

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

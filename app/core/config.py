"""Application settings.

``.env`` is loaded once at import. Values are read from the environment on every
``get_settings()`` call so tests can override them with monkeypatch.
Secrets are never printed or logged.
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=True)  # the .env file wins over stale variables set elsewhere on the computer


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    azure_endpoint: str
    azure_api_key: str
    azure_api_version: str
    azure_deployment: str
    database_url: str
    upload_dir: Path
    max_upload_mb: int
    max_resume_chars: int
    demo_hr_email: str
    demo_hr_password: str
    voice_provider: str = "mock"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    elevenlabs_tts_model: str = "eleven_flash_v2_5"
    elevenlabs_stt_model: str = "scribe_v1"
    elevenlabs_language: str = ""
    echo_announce_ai: bool = False
    call_link_base_url: str = ""         # address candidates open (ngrok https URL, or http://localhost:8501 to test). Empty = old queue mode
    call_link_hours: int = 72            # how long an emailed call link works
    email_provider: str = "mock"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_from_name: str = "HireLens Recruiting"
    email_reply_to: str = ""
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    interview_timezone: str = "Asia/Karachi"
    interview_day_start: int = 10      # first interview of the day starts at 10:00
    interview_day_end: int = 17        # last interview must end by 17:00
    interview_notice_hours: int = 24   # earliest slot is this long after the click
    interview_days_ahead: int = 14


def get_settings() -> Settings:
    env = os.getenv
    return Settings(
        llm_provider=env("LLM_PROVIDER", "offline").strip().lower(),
        azure_endpoint=env("AZURE_OPENAI_ENDPOINT", "").strip(),
        azure_api_key=env("AZURE_OPENAI_API_KEY", "").strip(),
        azure_api_version=env("AZURE_OPENAI_API_VERSION", "2025-04-01-preview").strip(),
        azure_deployment=env("CHAT_DEPLOYMENT", "gpt-4o").strip(),
        database_url=env("DATABASE_URL", f"sqlite:///{(ROOT / 'hirelens.db').as_posix()}"),
        upload_dir=Path(env("UPLOAD_DIR", str(ROOT / "data" / "uploads"))),
        max_upload_mb=int(env("MAX_UPLOAD_MB", "5")),
        max_resume_chars=int(env("MAX_RESUME_CHARS", "20000")),
        demo_hr_email=env("DEMO_HR_EMAIL", "admin"),
        demo_hr_password=env("DEMO_HR_PASSWORD", "admin123"),
        voice_provider=env("VOICE_PROVIDER", "mock").strip().lower(),
        elevenlabs_api_key=env("ELEVENLABS_API_KEY", "").strip(),
        elevenlabs_voice_id=env("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM").strip(),
        elevenlabs_tts_model=env("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5").strip(),
        elevenlabs_stt_model=env("ELEVENLABS_STT_MODEL", "scribe_v1").strip(),
        elevenlabs_language=env("ELEVENLABS_LANGUAGE", "").strip(),
        echo_announce_ai=env("ECHO_ANNOUNCE_AI", "false").strip().lower() in ("1", "true", "yes", "on"),
        call_link_base_url=env("CALL_LINK_BASE_URL", "").strip().rstrip("/"),
        call_link_hours=int(env("CALL_LINK_HOURS", "72") or 72),
        email_provider=env("EMAIL_PROVIDER", "mock").strip().lower(),
        smtp_host=env("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=int(env("SMTP_PORT", "587") or 587),
        smtp_user=env("SMTP_USER", "").strip(),
        smtp_password=env("SMTP_PASSWORD", "").replace(" ", "").strip(),
        email_from=env("EMAIL_FROM", "").strip(),
        email_from_name=env("EMAIL_FROM_NAME", "HireLens Recruiting").strip(),
        email_reply_to=env("EMAIL_REPLY_TO", "").strip(),
        imap_host=env("IMAP_HOST", "imap.gmail.com").strip(),
        imap_port=int(env("IMAP_PORT", "993") or 993),
        imap_user=(env("IMAP_USER", "") or env("SMTP_USER", "")).strip(),
        imap_password=(env("IMAP_PASSWORD", "") or env("SMTP_PASSWORD", "")).replace(" ", "").strip(),
        interview_timezone=env("INTERVIEW_TIMEZONE", "Asia/Karachi").strip(),
        interview_day_start=int(env("INTERVIEW_DAY_START", "10") or 10),
        interview_day_end=int(env("INTERVIEW_DAY_END", "17") or 17),
        interview_notice_hours=int(env("INTERVIEW_NOTICE_HOURS", "24") or 24),
        interview_days_ahead=int(env("INTERVIEW_DAYS_AHEAD", "14") or 14),
    )

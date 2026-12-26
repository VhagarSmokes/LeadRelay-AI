"""Environment configuration. Demo mode never sends a real SMS."""
import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


@dataclass(frozen=True)
class Settings:
    mode: str = "demo"
    database_url: str = "sqlite:///leadrelay.sqlite3"
    sandbox_url: str = "http://127.0.0.1:8765"
    account_sid: str = ""
    auth_token: str = ""
    from_number: str = ""
    public_webhook_url: str = ""
    openai_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    crm_url: str = ""
    crm_token: str = ""

    @classmethod
    def load(cls):
        cfg = cls(
            mode=os.getenv("MODE", "demo"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///leadrelay.sqlite3"),
            sandbox_url=os.getenv("SANDBOX_URL", "http://127.0.0.1:8765"),
            account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
            auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
            from_number=os.getenv("TWILIO_FROM", ""),
            public_webhook_url=os.getenv("PUBLIC_WEBHOOK_URL", ""),
            openai_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            crm_url=os.getenv("CRM_URL", ""),
            crm_token=os.getenv("CRM_TOKEN", ""),
        )
        if cfg.mode not in ("demo", "live"):
            raise ValueError("MODE must be demo or live")
        if cfg.mode == "live":
            mandatory = ("account_sid", "auth_token", "from_number",
                         "public_webhook_url", "openai_key", "crm_url", "crm_token")
            missing = [key for key in mandatory if not getattr(cfg, key)]
            if missing:
                raise ValueError("Missing live configuration: " + ", ".join(missing))
        return cfg

"""Environment-backed configuration for the demo application."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    gigachat_credentials: str | None
    gigachat_scope: str
    gigachat_model: str
    gigachat_base_url: str
    gigachat_ca_bundle_file: str | None
    telegram_bot_token: str | None
    auth_jwt_secret: str | None
    auth_token_ttl_minutes: int
    wallet_max_topup_minor: int
    app_env: str
    reminder_upcoming_window_days: int = 2

    @classmethod
    def from_env(cls) -> Settings:
        credentials = os.getenv("GIGACHAT_CREDENTIALS", "").strip()
        ca_bundle = os.getenv("GIGACHAT_CA_BUNDLE_FILE", "").strip()
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        jwt_secret = os.getenv("AUTH_JWT_SECRET", "").strip()
        token_ttl = int(os.getenv("AUTH_TOKEN_TTL_MINUTES", "60"))
        wallet_max_topup_minor = int(os.getenv("WALLET_MAX_TOPUP_MINOR", "10000000"))
        window = os.getenv("REMINDER_UPCOMING_WINDOW_DAYS", "2")
        if not window.isascii() or not window.isdecimal() or int(window) <= 0:
            raise ValueError("REMINDER_UPCOMING_WINDOW_DAYS must be a positive integer")
        return cls(
            reminder_upcoming_window_days=int(window),
            database_path=Path(
                os.getenv("SPLITLAB_DB_PATH", ".splitlab/events.sqlite3")
            ),
            gigachat_credentials=credentials or None,
            gigachat_scope=os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            gigachat_model=os.getenv("GIGACHAT_MODEL", "GigaChat"),
            gigachat_base_url=os.getenv(
                "GIGACHAT_BASE_URL", "https://api.giga.chat/v1"
            ),
            gigachat_ca_bundle_file=ca_bundle or None,
            telegram_bot_token=bot_token or None,
            auth_jwt_secret=jwt_secret or None,
            auth_token_ttl_minutes=token_ttl,
            wallet_max_topup_minor=wallet_max_topup_minor,
            app_env=os.getenv("SPLITLAB_ENV", "development").strip().lower(),
        )


settings = Settings.from_env()

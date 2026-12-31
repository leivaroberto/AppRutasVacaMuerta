from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_ids: tuple[str, ...]
    timezone: str
    route_sources_file: Path
    request_timeout_seconds: float
    crowd_reports_db: Path
    crowd_report_max_age_hours: float
    tomtom_api_key: str
    tomtom_segments_file: Path

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Zona horaria inválida: {self.timezone}") from exc
        if self.request_timeout_seconds <= 0:
            raise ValueError("REQUEST_TIMEOUT_SECONDS debe ser mayor que cero.")
        if self.crowd_report_max_age_hours <= 0:
            raise ValueError("CROWD_REPORT_MAX_AGE_HOURS debe ser mayor que cero.")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_ids=tuple(
                chat_id.strip()
                for chat_id in os.getenv("TELEGRAM_CHAT_IDS", "").split(",")
                if chat_id.strip()
            ),
            timezone=os.getenv(
                "TIMEZONE", "America/Argentina/Salta"
            ).strip(),
            route_sources_file=Path(
                os.getenv("ROUTE_SOURCES_FILE", "route_sources.json")
            ),
            request_timeout_seconds=float(
                os.getenv("REQUEST_TIMEOUT_SECONDS", "20")
            ),
            crowd_reports_db=Path(
                os.getenv("CROWD_REPORTS_DB", "crowd_reports.db")
            ),
            crowd_report_max_age_hours=float(
                os.getenv("CROWD_REPORT_MAX_AGE_HOURS", "18")
            ),
            tomtom_api_key=os.getenv("TOMTOM_API_KEY", "").strip(),
            tomtom_segments_file=Path(
                os.getenv("TOMTOM_SEGMENTS_FILE", "traffic_segments.json")
            ),
        )

    def require_telegram(self) -> None:
        if not self.telegram_bot_token:
            raise ValueError("Falta TELEGRAM_BOT_TOKEN.")
        if not self.telegram_chat_ids:
            raise ValueError("Falta TELEGRAM_CHAT_IDS.")

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path


@dataclass(frozen=True)
class DriverReport:
    route: str
    location: str
    details: str
    reporter: str
    created_at: datetime


ROUTE_ALIASES = {
    "rn7": "RN 7",
    "ruta7": "RN 7",
    "22": "RN 22",
    "rn22": "RN 22",
    "ruta22": "RN 22",
    "151": "RN 151",
    "rn151": "RN 151",
    "ruta151": "RN 151",
    "rp7": "RP 7",
    "provincial7": "RP 7",
    "rutaprovincial7": "RP 7",
    "rp8": "RP 8",
    "provincial8": "RP 8",
    "rutaprovincial8": "RP 8",
    "rp17": "RP 17",
    "provincial17": "RP 17",
    "rutaprovincial17": "RP 17",
}


def parse_driver_report(text: str) -> tuple[str, str, str] | None:
    match = re.match(r"^/reporte(?:@\w+)?\s+(.+)$", text, re.IGNORECASE)
    if not match:
        return None
    fields = [field.strip() for field in match.group(1).split("|")]
    if len(fields) < 3:
        return None
    route_key = re.sub(r"[\s-]+", "", fields[0].lower())
    route = ROUTE_ALIASES.get(route_key)
    location = fields[1]
    details = " | ".join(fields[2:])
    if not route or not location or len(details) < 5:
        return None
    return route, location[:120], details[:700]


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS driver_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            reporter_id TEXT NOT NULL,
            reporter TEXT NOT NULL,
            route TEXT NOT NULL,
            location TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS bot_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    return connection


def save_report(
    path: Path,
    chat_id: str,
    reporter_id: str,
    reporter: str,
    route: str,
    location: str,
    details: str,
    now: datetime | None = None,
) -> bool:
    created_at = (now or datetime.now(UTC)).astimezone(UTC)
    dedupe_since = created_at - timedelta(minutes=10)
    with _connect(path) as connection:
        duplicate = connection.execute(
            """
            SELECT 1 FROM driver_reports
            WHERE reporter_id = ? AND route = ? AND location = ?
              AND details = ? AND created_at >= ?
            LIMIT 1
            """,
            (
                reporter_id,
                route,
                location,
                details,
                dedupe_since.isoformat(),
            ),
        ).fetchone()
        if duplicate:
            return False
        connection.execute(
            """
            INSERT INTO driver_reports (
                chat_id, reporter_id, reporter, route, location, details, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chat_id,
                reporter_id,
                reporter[:100],
                route,
                location,
                details,
                created_at.isoformat(),
            ),
        )
    return True


def recent_reports(
    path: Path, max_age_hours: float, now: datetime | None = None
) -> list[DriverReport]:
    threshold = (now or datetime.now(UTC)) - timedelta(hours=max_age_hours)
    with _connect(path) as connection:
        connection.execute(
            "DELETE FROM driver_reports WHERE created_at < ?",
            (threshold.isoformat(),),
        )
        rows = connection.execute(
            """
            SELECT route, location, details, reporter, created_at
            FROM driver_reports
            WHERE created_at >= ?
            ORDER BY created_at DESC
            LIMIT 30
            """,
            (threshold.isoformat(),),
        ).fetchall()
    return [
        DriverReport(
            route=row[0],
            location=row[1],
            details=row[2],
            reporter=row[3],
            created_at=datetime.fromisoformat(row[4]),
        )
        for row in rows
    ]


def get_update_offset(path: Path) -> int | None:
    with _connect(path) as connection:
        row = connection.execute(
            "SELECT value FROM bot_state WHERE key = 'telegram_update_offset'"
        ).fetchone()
    return int(row[0]) if row else None


def set_update_offset(path: Path, offset: int) -> None:
    with _connect(path) as connection:
        connection.execute(
            """
            INSERT INTO bot_state (key, value) VALUES ('telegram_update_offset', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(offset),),
        )

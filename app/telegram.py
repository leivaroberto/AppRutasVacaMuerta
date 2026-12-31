from __future__ import annotations

import asyncio
import html
import logging
import re

import httpx

from app.config import Settings
from app.crowd_reports import (
    get_update_offset,
    parse_driver_report,
    save_report,
    set_update_offset,
)

logger = logging.getLogger(__name__)


def split_message(text: str, max_length: int = 3_900) -> tuple[str, ...]:
    parts: list[str] = []
    current: list[str] = []
    length = 0
    for line in text.splitlines():
        line_length = len(line) + 1
        if line_length > max_length:
            if current:
                parts.append("\n".join(current))
                current = []
                length = 0
            for start in range(0, len(line), max_length):
                parts.append(line[start : start + max_length])
            continue
        if current and length + line_length > max_length:
            parts.append("\n".join(current))
            current = []
            length = 0
        current.append(line)
        length += line_length
    if current:
        parts.append("\n".join(current))
    return tuple(parts)


async def send_telegram_message(
    client: httpx.AsyncClient,
    token: str,
    chat_ids: tuple[str, ...],
    text: str,
    parse_mode: str = "HTML",
) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for chat_id in chat_ids:
        for part in split_message(text):
            response = await client.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": part,
                    "parse_mode": parse_mode,
                },
            )
            response.raise_for_status()
            payload = response.json()
            if not payload.get("ok"):
                raise RuntimeError(
                    f"Telegram rechazó el mensaje para {chat_id}: {payload}"
                )
            await asyncio.sleep(0.05)


async def _send_chat_message(
    client: httpx.AsyncClient, token: str, chat_id: str, text: str
) -> None:
    await send_telegram_message(client, token, (chat_id,), text, "HTML")


async def process_telegram_updates(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    offset = get_update_offset(settings.crowd_reports_db)
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/getUpdates"
    params: dict[str, str | int] = {"timeout": 30, "allowed_updates": '["message"]'}
    if offset is not None:
        params["offset"] = offset
    response = await client.get(
        url,
        params=params,
        timeout=settings.request_timeout_seconds + 35,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram no devolvió actualizaciones: {payload}")
    for update in payload.get("result", []):
        next_offset = int(update["update_id"]) + 1
        set_update_offset(settings.crowd_reports_db, next_offset)
        message = update.get("message") or {}
        chat_id = str(message.get("chat", {}).get("id", ""))
        text = str(message.get("text", "")).strip()
        if chat_id not in settings.telegram_chat_ids:
            continue
        reporter_data = message.get("from") or {}
        reporter_id = str(reporter_data.get("id", ""))
        reporter = (
            " ".join(
                part
                for part in (
                    reporter_data.get("first_name"),
                    reporter_data.get("last_name"),
                )
                if part
            )
            or reporter_data.get("username")
            or "chofer"
        )
        parsed = parse_driver_report(text)
        if parsed:
            route, location, details = parsed
            created = save_report(
                settings.crowd_reports_db,
                chat_id,
                reporter_id,
                reporter,
                route,
                location,
                details,
            )
            reply = (
                "✅ Reporte recibido y marcado como no verificado: "
                f"<b>{route}</b>, {html.escape(location)}."
                if created
                else "ℹ️ Ese reporte ya fue recibido recientemente."
            )
            await _send_chat_message(client, settings.telegram_bot_token, chat_id, reply)
        elif re.match(r"^/reporte(?:@\w+)?(?:\s|$)", text, re.IGNORECASE):
            await _send_chat_message(
                client,
                settings.telegram_bot_token,
                chat_id,
                "⚠️ Formato incompleto. Use:\n"
                "/reporte RN 22 | cruce de Añelo | corte parcial | demora 40 min\n"
                "Indique el tipo de ruta: RN 7, RN 22, RN 151, RP 7, RP 8 o RP 17.",
            )
        elif re.match(r"^/ayuda(?:@\w+)?(?:\s|$)", text, re.IGNORECASE):
            await _send_chat_message(
                client,
                settings.telegram_bot_token,
                chat_id,
                "<b>Reportar una novedad:</b>\n"
                "/reporte RN 22 | cruce de Añelo | corte parcial | demora 40 min\n"
                "Rutas admitidas: RN 7, RN 22, RN 151, RP 7, RP 8 y RP 17.",
            )

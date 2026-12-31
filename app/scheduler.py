from __future__ import annotations

import asyncio
import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import Settings
from app.service import create_report
from app.telegram import process_telegram_updates

logger = logging.getLogger(__name__)


async def run_scheduler(settings: Settings) -> None:
    settings.require_telegram()
    scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.timezone))
    scheduler.add_job(
        create_report,
        CronTrigger(
            hour="5,16", minute=30, timezone=ZoneInfo(settings.timezone)
        ),
        args=[settings],
        id="daily-road-reports",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3_600,
    )
    scheduler.start()
    poll_task = asyncio.create_task(poll_telegram(settings))
    logger.info(
        "Programados reportes diarios a las 05:30 y 16:30 (%s).",
        settings.timezone,
    )
    try:
        while True:
            await asyncio.sleep(60)
    except asyncio.CancelledError:
        poll_task.cancel()
        try:
            await poll_task
        except asyncio.CancelledError:
            pass
        scheduler.shutdown(wait=False)
        raise


async def poll_telegram(settings: Settings) -> None:
    import httpx

    async with httpx.AsyncClient(
        headers={"User-Agent": "AlertasRutasVacaMuerta/1.0"}
    ) as client:
        while True:
            try:
                await process_telegram_updates(client, settings)
            except (httpx.HTTPError, RuntimeError) as exc:
                logger.error("No se pudieron leer reportes de Telegram: %s", exc)
                await asyncio.sleep(15)

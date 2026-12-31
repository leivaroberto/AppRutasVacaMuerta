from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.config import Settings
from app.crowd_reports import recent_reports
from app.models import Report, RouteFinding
from app.report import build_report
from app.routes import deduplicate_news_findings, get_route_status, load_sources
from app.telegram import send_telegram_message
from app.tomtom import get_tomtom_traffic, load_traffic_segments
from app.weather import get_weather

logger = logging.getLogger(__name__)


def _crowd_findings(settings: Settings) -> list[RouteFinding]:
    local_zone = ZoneInfo(settings.timezone)
    return [
        RouteFinding(
            route=report.route,
            source="Reporte de choferes (no verificado)",
            details=(
                (
                    f"{report.location}: {report.details} "
                    f"[{report.created_at.astimezone(local_zone):%d/%m %H:%M}, "
                    f"por {report.reporter}]"
                ),
            ),
        )
        for report in recent_reports(
            settings.crowd_reports_db,
            settings.crowd_report_max_age_hours,
        )
    ]


async def create_report(settings: Settings) -> Report:
    settings.require_telegram()
    async with httpx.AsyncClient(
        timeout=settings.request_timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": "AlertasRutasVacaMuerta/1.0"},
    ) as client:
        sources = load_sources(settings.route_sources_file)
        now = datetime.now(ZoneInfo(settings.timezone))
        route_tasks = [
            get_route_status(client, source, now) for source in sources
        ]
        traffic_segments = []
        traffic_error = None
        if settings.tomtom_api_key:
            try:
                traffic_segments = load_traffic_segments(
                    settings.tomtom_segments_file
                )
            except (OSError, ValueError) as exc:
                traffic_error = f"No se pudo cargar la configuración TomTom: {exc}"
            else:
                if not traffic_segments:
                    traffic_error = "No hay tramos TomTom habilitados."
        weather_result, traffic_result, *route_groups = await asyncio.gather(
            get_weather(client),
            get_tomtom_traffic(
                client, settings.tomtom_api_key, traffic_segments
            ),
            *route_tasks,
            return_exceptions=True,
        )
        weather_error: str | None = None
        if isinstance(weather_result, Exception):
            weather = []
            weather_error = f"No se pudo consultar Open-Meteo: {weather_result}"
        else:
            weather = weather_result
        if isinstance(traffic_result, Exception):
            traffic = []
            traffic_error = f"No se pudo procesar TomTom: {traffic_result}"
        else:
            traffic = traffic_result
        for index, group in enumerate(route_groups):
            if isinstance(group, Exception):
                route_groups[index] = [
                    RouteFinding(
                        source=sources[index].name,
                        route=route,
                        error=(
                            f"No se pudo procesar {sources[index].name}: {group}"
                        ),
                        is_news=sources[index].kind == "news",
                    )
                    for route in sources[index].routes
                ]
        findings = deduplicate_news_findings(
            [item for group in route_groups for item in group]
        )
        findings.extend(_crowd_findings(settings))
        report = build_report(
            weather,
            findings,
            settings.timezone,
            weather_error=weather_error,
            traffic=traffic,
            traffic_error=traffic_error,
        )
        await send_telegram_message(
            client,
            settings.telegram_bot_token,
            settings.telegram_chat_ids,
            report.text,
        )
        return report


async def preview_report(settings: Settings) -> Report:
    async with httpx.AsyncClient(
        timeout=settings.request_timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": "AlertasRutasVacaMuerta/1.0"},
    ) as client:
        sources = load_sources(settings.route_sources_file)
        now = datetime.now(ZoneInfo(settings.timezone))
        traffic_segments = []
        traffic_error = None
        if settings.tomtom_api_key:
            try:
                traffic_segments = load_traffic_segments(
                    settings.tomtom_segments_file
                )
            except (OSError, ValueError) as exc:
                traffic_error = f"No se pudo cargar la configuración TomTom: {exc}"
            else:
                if not traffic_segments:
                    traffic_error = "No hay tramos TomTom habilitados."
        weather_result, traffic_result, *route_groups = await asyncio.gather(
            get_weather(client),
            get_tomtom_traffic(
                client, settings.tomtom_api_key, traffic_segments
            ),
            *(get_route_status(client, source, now) for source in sources),
            return_exceptions=True,
        )
        weather_error: str | None = None
        if isinstance(weather_result, Exception):
            weather = []
            weather_error = f"No se pudo consultar Open-Meteo: {weather_result}"
        else:
            weather = weather_result
        if isinstance(traffic_result, Exception):
            traffic = []
            traffic_error = f"No se pudo procesar TomTom: {traffic_result}"
        else:
            traffic = traffic_result
        for index, group in enumerate(route_groups):
            if isinstance(group, Exception):
                route_groups[index] = [
                    RouteFinding(
                        source=sources[index].name,
                        route=route,
                        error=(
                            f"No se pudo procesar {sources[index].name}: {group}"
                        ),
                        is_news=sources[index].kind == "news",
                    )
                    for route in sources[index].routes
                ]
        findings = deduplicate_news_findings(
            [item for group in route_groups for item in group]
        )
        findings.extend(_crowd_findings(settings))
        return build_report(
            weather,
            findings,
            settings.timezone,
            weather_error=weather_error,
            traffic=traffic,
            traffic_error=traffic_error,
        )

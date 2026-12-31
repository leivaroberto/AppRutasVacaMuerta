from __future__ import annotations

import html
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Report, RouteFinding, TrafficReading, WeatherReading
from app.routes import ROUTES
from app.weather import weather_description


def _route_alert_prefix(detail: str) -> str:
    normalized = detail.lower()
    categories: list[str] = []
    if any(term in normalized for term in ("corte", "cortada", "cortado")):
        categories.append("CORTE")
    if any(
        term in normalized
        for term in ("desvío", "desvio", "alternativa")
    ):
        categories.append("DESVÍO")
    if any(
        term in normalized
        for term in (
            "demora",
            "demorado",
            "retraso",
            "tardanza",
            "circulación lenta",
            "circulacion lenta",
            "tiempo estimado",
        )
    ):
        categories.append("DEMORA")
    if not categories:
        return "•"
    return f"🚧 <b>{' / '.join(categories)}</b>"


def _weather_alert(reading: WeatherReading) -> str:
    alerts: list[str] = []
    if reading.weather_code in {45, 48} or (
        reading.visibility_m is not None and reading.visibility_m < 1_000
    ):
        alerts.append("⚠️ Niebla/visibilidad reducida")
    if reading.wind_kmh >= 45 or reading.gust_kmh >= 65:
        alerts.append("⚠️ Viento fuerte")
    elif reading.wind_kmh >= 25 or reading.gust_kmh >= 40:
        alerts.append("• Viento moderado")
    if reading.precipitation_mm > 0:
        alerts.append("• Precipitación")
    return " | ".join(alerts) if alerts else "• Sin alertas meteorológicas detectadas"


def build_report(
    weather: list[WeatherReading],
    route_findings: list[RouteFinding],
    timezone: str,
    now: datetime | None = None,
    weather_error: str | None = None,
    traffic: list[TrafficReading] | None = None,
    traffic_error: str | None = None,
) -> Report:
    current = (now or datetime.now(ZoneInfo(timezone))).astimezone(ZoneInfo(timezone))
    lines = [
        "<b>ALERTA VIAL — VACA MUERTA</b>",
        f"<b>{current:%d/%m/%Y — %H:%M}</b>",
        "",
        "<b>CLIMA</b>",
    ]
    for reading in weather:
        visibility = (
            f", visibilidad {reading.visibility_m / 1000:.1f} km"
            if reading.visibility_m is not None
            else ""
        )
        lines.append(
            f"<b>{html.escape(reading.location)}</b>: "
            f"{weather_description(reading.weather_code)}, "
            f"{reading.temperature_c:.0f} °C, viento {reading.wind_kmh:.0f} km/h "
            f"(ráfagas {reading.gust_kmh:.0f} km/h), "
            f"{reading.precipitation_mm:.1f} mm{visibility}"
        )
        lines.append(_weather_alert(reading))
    if weather_error:
        lines.append(f"⚠️ {html.escape(weather_error)}")

    traffic = traffic or []
    if traffic or traffic_error:
        lines.extend(["", "<b>TRÁFICO TOMTOM</b>"])
        if traffic_error:
            lines.append(f"⚠️ {html.escape(traffic_error)}")
        for reading in traffic:
            if reading.error:
                lines.append(
                    f"⚠️ <b>{html.escape(reading.route)}</b> — "
                    f"{html.escape(reading.segment)}: {html.escape(reading.error)}"
                )
                continue
            detail = (
                f"<b>{html.escape(reading.route)}</b> — "
                f"{html.escape(reading.segment)}"
            )
            if reading.distance_km is not None:
                detail += f" ({reading.distance_km:.1f} km)"
            detail += (
                f": {reading.normal_minutes} min normal, "
                f"{reading.current_minutes} min actual, "
                f"demora estimada {reading.delay_minutes} min."
            )
            lines.append(f"🚧 {detail}" if (reading.delay_minutes or 0) > 0 else f"• {detail}")

    lines.extend(["", "<b>RUTAS</b>"])
    grouped: dict[str, list[RouteFinding]] = defaultdict(list)
    for finding in route_findings:
        grouped[finding.route].append(finding)

    had_errors = (
        weather_error is not None
        or traffic_error is not None
        or any(reading.error is not None for reading in traffic)
    )
    if not grouped:
        had_errors = True
        lines.append(
            "⚠️ No hay fuentes viales habilitadas. Configure route_sources.json."
        )
    else:
        for route in ROUTES:
            lines.append(f"<b>{route}</b>")
            findings = grouped.get(route, [])
            if not findings:
                had_errors = True
                lines.append("⚠️ Sin fuente configurada")
                continue
            for finding in findings:
                if finding.error:
                    had_errors = True
                    lines.append(f"⚠️ {html.escape(finding.error)}")
                elif finding.details:
                    for detail in finding.details:
                        lines.append(
                            f"{_route_alert_prefix(detail)} "
                            f"[{html.escape(finding.source)}] "
                            f"{html.escape(detail)}"
                        )
                else:
                    lines.append(
                        f"• [{html.escape(finding.source)}] "
                        + (
                            "Sin novedades periodísticas recientes."
                            if finding.is_news
                            else "Sin avisos que mencionen la ruta o la zona."
                        )
                    )

    lines.extend(
        [
            "",
            "Fuentes: Open-Meteo, TomTom cuando esté configurado y fuentes viales. "
            "Verifique siempre señalización y avisos oficiales antes de salir.",
        ]
    )
    return Report("\n".join(lines), had_errors)

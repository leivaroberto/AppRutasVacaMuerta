from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WeatherReading:
    location: str
    temperature_c: float
    weather_code: int
    wind_kmh: float
    gust_kmh: float
    precipitation_mm: float
    visibility_m: float | None
    observed_at: str
    source_url: str


@dataclass(frozen=True)
class RouteFinding:
    source: str
    route: str
    details: tuple[str, ...] = ()
    error: str | None = None
    is_news: bool = False


@dataclass(frozen=True)
class TrafficReading:
    route: str
    segment: str
    normal_minutes: int | None = None
    current_minutes: int | None = None
    delay_minutes: int | None = None
    distance_km: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class Report:
    text: str
    had_errors: bool

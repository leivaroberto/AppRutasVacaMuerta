from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.models import TrafficReading
from app.routes import ROUTES


@dataclass(frozen=True)
class TrafficSegment:
    route: str
    name: str
    origin: tuple[float, float]
    destination: tuple[float, float]
    waypoints: tuple[tuple[float, float], ...] = ()


def _coordinates(value: Any, field: str, name: str) -> tuple[float, float]:
    if not isinstance(value, dict):
        raise ValueError(f"'{field}' debe ser un objeto en el tramo '{name}'")
    latitude = float(value["latitude"])
    longitude = float(value["longitude"])
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError(f"Coordenadas inválidas en el tramo '{name}'")
    return latitude, longitude


def load_traffic_segments(path: Path) -> list[TrafficSegment]:
    if not path.exists():
        raise FileNotFoundError(
            f"No existe el archivo de tramos TomTom: {path}"
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("segments"), list):
        raise ValueError("traffic_segments.json debe contener un arreglo 'segments'.")

    segments: list[TrafficSegment] = []
    for item in payload["segments"]:
        if not isinstance(item, dict):
            raise ValueError("Cada tramo TomTom debe ser un objeto JSON.")
        if not item.get("enabled", True):
            continue
        name = str(item.get("name", "")).strip()
        route = str(item.get("route", "")).strip()
        if not name:
            raise ValueError("Cada tramo TomTom debe incluir 'name'.")
        if route not in ROUTES:
            raise ValueError(f"Ruta no admitida en el tramo '{name}': {route}")
        raw_waypoints = item.get("waypoints", [])
        if not isinstance(raw_waypoints, list):
            raise ValueError(f"'waypoints' debe ser una lista en el tramo '{name}'")
        waypoints = tuple(
            _coordinates(value, "waypoints", name) for value in raw_waypoints
        )
        segments.append(
            TrafficSegment(
                route=route,
                name=name,
                origin=_coordinates(item.get("origin"), "origin", name),
                destination=_coordinates(
                    item.get("destination"), "destination", name
                ),
                waypoints=waypoints,
            )
        )
    return segments


def _minutes(value: Any) -> int | None:
    if not isinstance(value, (int, float)):
        return None
    return max(0, round(value / 60))


async def get_tomtom_traffic(
    client: httpx.AsyncClient,
    api_key: str,
    segments: list[TrafficSegment],
) -> list[TrafficReading]:
    readings: list[TrafficReading] = []
    for segment in segments:
        origin = f"{segment.origin[0]},{segment.origin[1]}"
        destination = f"{segment.destination[0]},{segment.destination[1]}"
        points = (
            f"{origin}:"
            + ":".join(f"{latitude},{longitude}" for latitude, longitude in segment.waypoints)
            + (":" if segment.waypoints else "")
            + destination
        )
        url = (
            "https://api.tomtom.com/routing/1/calculateRoute/"
            f"{points}/json"
        )
        try:
            response = await client.get(
                url,
                params={
                    "key": api_key,
                    "traffic": "true",
                    "travelMode": "car",
                    "routeType": "fastest",
                    "computeTravelTimeFor": "all",
                },
            )
            response.raise_for_status()
            payload = response.json()
            routes = payload.get("routes")
            if not isinstance(routes, list) or not routes:
                raise ValueError("La respuesta no contiene rutas.")
            summary = routes[0].get("summary")
            if not isinstance(summary, dict):
                raise ValueError("La respuesta no contiene el resumen del tramo.")
            normal = _minutes(summary.get("noTrafficTravelTimeInSeconds"))
            current = _minutes(summary.get("travelTimeInSeconds"))
            delay = _minutes(summary.get("trafficDelayInSeconds"))
            if current is None:
                raise ValueError("TomTom no devolvió un tiempo actual para el tramo.")
            if delay is None and current is not None and normal is not None:
                delay = max(0, current - normal)
            if delay is None:
                raise ValueError("TomTom no informó demora para este tramo.")
            if normal is None:
                normal = max(0, current - delay)
            distance = summary.get("lengthInMeters")
            readings.append(
                TrafficReading(
                    route=segment.route,
                    segment=segment.name,
                    normal_minutes=normal,
                    current_minutes=current,
                    delay_minutes=delay,
                    distance_km=(
                        round(float(distance) / 1000, 1)
                        if isinstance(distance, (int, float))
                        else None
                    ),
                )
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            readings.append(
                TrafficReading(
                    route=segment.route,
                    segment=segment.name,
                    error=f"TomTom respondió HTTP {status}.",
                )
            )
        except httpx.HTTPError:
            readings.append(
                TrafficReading(
                    route=segment.route,
                    segment=segment.name,
                    error="No se pudo consultar TomTom.",
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            readings.append(
                TrafficReading(
                    route=segment.route,
                    segment=segment.name,
                    error=f"Datos de tráfico no disponibles: {exc}",
                )
            )
    return readings

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from app.models import WeatherReading

LOCATIONS: dict[str, tuple[float, float]] = {
    "Añelo": (-38.354, -68.789),
    "San Patricio del Chañar": (-38.181, -68.303),
}

WEATHER_DESCRIPTIONS: dict[int, str] = {
    0: "despejado",
    1: "mayormente despejado",
    2: "parcialmente nublado",
    3: "nublado",
    45: "niebla",
    48: "niebla con escarcha",
    51: "llovizna ligera",
    53: "llovizna moderada",
    55: "llovizna intensa",
    56: "llovizna helada",
    57: "llovizna helada intensa",
    61: "lluvia ligera",
    63: "lluvia moderada",
    65: "lluvia intensa",
    66: "lluvia helada",
    67: "lluvia helada intensa",
    71: "nieve ligera",
    73: "nieve moderada",
    75: "nieve intensa",
    77: "granos de nieve",
    80: "chubascos ligeros",
    81: "chubascos moderados",
    82: "chubascos intensos",
    85: "nevadas ligeras",
    86: "nevadas intensas",
    95: "tormenta",
    96: "tormenta con granizo",
    99: "tormenta intensa con granizo",
}


def weather_description(code: int) -> str:
    return WEATHER_DESCRIPTIONS.get(code, f"código meteorológico {code}")


async def get_weather(
    client: httpx.AsyncClient,
) -> list[WeatherReading]:
    coordinates = list(LOCATIONS.values())
    params = {
        "latitude": ",".join(str(value[0]) for value in coordinates),
        "longitude": ",".join(str(value[1]) for value in coordinates),
        "current": (
            "temperature_2m,weather_code,wind_speed_10m,wind_gusts_10m,"
            "precipitation,visibility"
        ),
        "wind_speed_unit": "kmh",
        "timezone": "auto",
    }
    response = await client.get(
        "https://api.open-meteo.com/v1/forecast", params=params
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        data = [data]

    readings: list[WeatherReading] = []
    for location, item in zip(LOCATIONS, data, strict=True):
        current = item["current"]
        readings.append(
            WeatherReading(
                location=location,
                temperature_c=float(current["temperature_2m"]),
                weather_code=int(current["weather_code"]),
                wind_kmh=float(current["wind_speed_10m"]),
                gust_kmh=float(current["wind_gusts_10m"]),
                precipitation_mm=float(current["precipitation"]),
                visibility_m=(
                    float(current["visibility"])
                    if current.get("visibility") is not None
                    else None
                ),
                observed_at=str(current["time"]),
                source_url=(
                    "https://open-meteo.com/en/docs?"
                    + urlencode(
                        {
                            "latitude": LOCATIONS[location][0],
                            "longitude": LOCATIONS[location][1],
                        }
                    )
                ),
            )
        )
    return readings

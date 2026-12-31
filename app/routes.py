from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.models import RouteFinding

ROUTES = ("RN 7", "RN 22", "RN 151", "RP 7", "RP 8", "RP 17")
ALERT_TERMS = (
    "corte",
    "cortada",
    "cortado",
    "inhabilitad",
    "cerrad",
    "accidente",
    "siniestro",
    "niebla",
    "viento",
    "nevada",
    "nieve",
    "hielo",
    "precaución",
    "precaucion",
    "desvío",
    "desvio",
    "alternativa",
    "demora",
    "demorado",
    "retraso",
    "tardanza",
    "circulación lenta",
    "circulacion lenta",
    "tiempo estimado",
    "carril reducido",
    "tránsito interrumpido",
    "transito interrumpido",
)


@dataclass(frozen=True)
class RouteSource:
    name: str
    url: str
    format: str
    routes: tuple[str, ...]
    locations: tuple[str, ...]
    selector: str | None = None
    kind: str = "official"
    max_age_hours: float = 24.0
    article_selector: str | None = None
    date_selector: str | None = None
    link_selector: str | None = None


def load_sources(path: Path) -> list[RouteSource]:
    if not path.exists():
        raise FileNotFoundError(
            f"No existe el archivo de fuentes viales: {path}. "
            "Copie route_sources.example.json a route_sources.json."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("sources"), list):
        raise ValueError(
            "route_sources.json debe contener un arreglo 'sources'."
        )
    sources: list[RouteSource] = []
    for item in payload.get("sources", []):
        if not isinstance(item, dict):
            raise ValueError("Cada fuente vial debe ser un objeto JSON.")
        if not item.get("enabled", True):
            continue
        required = ("name", "url")
        missing = [key for key in required if not str(item.get(key, "")).strip()]
        if missing:
            raise ValueError(
                f"Faltan campos en una fuente vial: {', '.join(missing)}"
            )
        source_format = str(item.get("format", "html")).lower()
        if source_format not in {"html", "text", "json"}:
            raise ValueError(
                f"Formato inválido en '{item.get('name', '')}': {source_format}"
            )
        source_kind = str(item.get("type", "official")).lower()
        if source_kind not in {"official", "news"}:
            raise ValueError(
                f"Tipo inválido en '{item.get('name', '')}': {source_kind}"
            )
        if source_kind == "news" and source_format != "html":
            raise ValueError(
                f"La fuente periodística '{item.get('name', '')}' debe usar HTML"
            )
        max_age_hours = float(item.get("max_age_hours", 24.0))
        if max_age_hours <= 0:
            raise ValueError(
                f"max_age_hours debe ser mayor que cero en '{item.get('name', '')}'"
            )
        raw_routes = item.get("routes", ROUTES)
        if not isinstance(raw_routes, (list, tuple)):
            raise ValueError(
                f"'routes' debe ser una lista en '{item.get('name', '')}'"
            )
        routes = tuple(str(route).strip() for route in raw_routes if str(route).strip())
        if not routes:
            raise ValueError(
                f"La fuente '{item.get('name', '')}' debe incluir al menos una ruta"
            )
        sources.append(
            RouteSource(
                name=str(item["name"]),
                url=str(item["url"]),
                format=source_format,
                routes=routes,
                locations=tuple(item.get("locations", ())),
                selector=item.get("selector"),
                kind=source_kind,
                max_age_hours=max_age_hours,
                article_selector=item.get("article_selector"),
                date_selector=item.get("date_selector"),
                link_selector=item.get("link_selector"),
            )
        )
    return sources


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def extract_relevant_lines(
    content: Any, routes: tuple[str, ...], locations: tuple[str, ...]
) -> tuple[str, ...]:
    if isinstance(content, (dict, list)):
        text = json.dumps(content, ensure_ascii=False)
    else:
        text = str(content)
    fragments = re.split(r"[\r\n]+", text)
    route_patterns = [value.replace(" ", r"\s*") for value in routes]
    pattern = re.compile(
        "|".join(
            [re.escape(value) for value in locations]
            + route_patterns
            + [re.escape(term) for term in ALERT_TERMS]
        ),
        re.IGNORECASE,
    )
    route_or_location = re.compile(
        "|".join(
            [re.escape(value) for value in locations] + route_patterns
        ),
        re.IGNORECASE,
    )
    findings: list[str] = []
    for fragment in fragments:
        clean = _normalize(fragment)
        has_alert = any(term in clean.lower() for term in ALERT_TERMS)
        if (
            clean
            and pattern.search(clean)
            and (route_or_location.search(clean) and has_alert)
        ):
            if clean not in findings:
                findings.append(clean[:600])
    return tuple(findings[:8])


def _parse_publication_date(value: str, now: datetime) -> datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            parsed = None
    if parsed is None:
        for date_format in (
            "%d/%m/%Y %H:%M",
            "%Y-%m-%d %H:%M",
            "%d-%m-%Y %H:%M",
            "%d/%m/%Y",
            "%Y-%m-%d",
            "%d-%m-%Y",
        ):
            try:
                parsed = datetime.strptime(value, date_format)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=now.tzinfo)
    return parsed


def _article_publication_date(
    node: Any, source: RouteSource, now: datetime
) -> datetime | None:
    selectors = (
        source.date_selector,
        "time[datetime]",
        "[itemprop='datePublished'][datetime]",
        "[itemprop='datePublished'][content]",
        "meta[property='article:published_time'][content]",
        "meta[name='date'][content]",
    )
    for selector in selectors:
        if not selector:
            continue
        date_nodes = node.select(selector)
        for date_node in date_nodes:
            for attribute in ("datetime", "content", "date"):
                if date_node.get(attribute):
                    parsed = _parse_publication_date(
                        str(date_node[attribute]), now
                    )
                    if parsed:
                        return parsed
            parsed = _parse_publication_date(
                date_node.get_text(" ", strip=True), now
            )
            if parsed:
                return parsed
    return None


def _article_url(node: Any, source: RouteSource) -> str | None:
    link = node.select_one(source.link_selector) if source.link_selector else None
    if link is None:
        link = node if getattr(node, "name", None) == "a" else node.select_one("a[href]")
    if link is None or not link.get("href"):
        return None
    url = urljoin(source.url, str(link["href"]))
    return url if url.startswith(("http://", "https://")) else None


def _extract_news_details(
    soup: Any, source: RouteSource, now: datetime
) -> tuple[str, ...]:
    article_selector = source.article_selector or source.selector or "article"
    nodes = soup.select(article_selector)
    if not nodes and article_selector == "article":
        nodes = [soup]

    details: list[str] = []
    seen_urls: set[str] = set()
    for node in nodes:
        published_at = _article_publication_date(node, source, now)
        article_url = _article_url(node, source)
        if published_at is None or article_url is None:
            continue
        age = now - published_at.astimezone(now.tzinfo)
        if age < timedelta(0) or age > timedelta(hours=source.max_age_hours):
            continue
        canonical_url = article_url.rstrip("/")
        if canonical_url in seen_urls:
            continue
        relevant = extract_relevant_lines(
            " ".join(node.get_text("\n", strip=True).split()),
            source.routes,
            source.locations,
        )
        if not relevant:
            continue
        seen_urls.add(canonical_url)
        details.append(
            f"{relevant[0]} "
            f"[publicado {published_at:%d/%m/%Y %H:%M}] {canonical_url}"
        )
    return tuple(details[:8])


def deduplicate_news_findings(
    findings: list[RouteFinding],
) -> list[RouteFinding]:
    seen: set[tuple[str, str]] = set()
    deduplicated: list[RouteFinding] = []
    for finding in findings:
        if not finding.is_news:
            deduplicated.append(finding)
            continue
        details: list[str] = []
        for detail in finding.details:
            match = re.search(r"https?://\S+", detail)
            key = (
                finding.route,
                match.group(0).rstrip("/") if match else _normalize(detail).lower(),
            )
            if key in seen:
                continue
            seen.add(key)
            details.append(detail)
        deduplicated.append(
            RouteFinding(
                source=finding.source,
                route=finding.route,
                details=tuple(details),
                error=finding.error,
                is_news=True,
            )
        )
    return deduplicated


async def get_route_status(
    client: httpx.AsyncClient, source: RouteSource, now: datetime | None = None
) -> list[RouteFinding]:
    try:
        response = await client.get(source.url)
        response.raise_for_status()
        if source.kind == "news":
            soup = BeautifulSoup(response.text, "html.parser")
            details = _extract_news_details(
                soup, source, now or datetime.now().astimezone()
            )
        elif source.format == "json":
            details = extract_relevant_lines(
                response.json(), source.routes, source.locations
            )
        elif source.format == "text":
            details = extract_relevant_lines(
                response.text, source.routes, source.locations
            )
        else:
            soup = BeautifulSoup(response.text, "html.parser")
            selected = (
                soup.select(source.selector)
                if source.selector
                else soup.find_all(["p", "li", "tr", "article", "h1", "h2", "h3"])
            )
            content = "\n".join(node.get_text(" ", strip=True) for node in selected)
            details = extract_relevant_lines(content, source.routes, source.locations)
    except httpx.HTTPError as exc:
        return [
            RouteFinding(
                source=source.name,
                route=route,
                error=f"No se pudo consultar {source.name}: {exc}",
                is_news=source.kind == "news",
            )
            for route in source.routes
        ]
    except (ValueError, json.JSONDecodeError) as exc:
        return [
            RouteFinding(
                source=source.name,
                route=route,
                error=f"Respuesta inválida de {source.name}: {exc}",
                is_news=source.kind == "news",
            )
            for route in source.routes
        ]

    route_results: list[RouteFinding] = []
    for route in source.routes:
        route_texts = tuple(
            detail
            for detail in details
            if re.search(route.replace(" ", r"\s*"), detail, re.IGNORECASE)
        )
        if not route_texts:
            if source.kind == "news":
                route_results.append(
                    RouteFinding(source=source.name, route=route, is_news=True)
                )
                continue
            route_texts = tuple(
                detail
                for detail in details
                if any(
                    location.lower() in detail.lower()
                    for location in source.locations
                )
            ) if len(source.routes) == 1 else ()
        route_results.append(
            RouteFinding(
                source=source.name,
                route=route,
                details=route_texts,
                is_news=source.kind == "news",
            )
        )
    return route_results

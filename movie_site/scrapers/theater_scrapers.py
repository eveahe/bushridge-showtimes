from __future__ import annotations

import html
import json
import re
from datetime import datetime
from typing import Any

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from movie_site.models import Screening

USER_AGENT = "Mozilla/5.0 (compatible; MovieListingsBot/1.0)"
MONTH_PATTERN = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"


class ScrapeError(RuntimeError):
    pass


def _fetch_html(url: str) -> str:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    response.raise_for_status()
    return response.text


def scrape_theater(theater: dict[str, Any]) -> list[Screening]:
    strategy = theater.get("strategy")
    if strategy == "schema_event":
        return scrape_schema_events(theater)
    if strategy == "html_list":
        return scrape_html_list(theater)
    if strategy == "lowcinema_text":
        return scrape_lowcinema(theater)
    if strategy == "millennium_text":
        return scrape_millennium(theater)
    if strategy == "uniondocs_events":
        return scrape_uniondocs(theater)
    if strategy == "lightindustry_calendar":
        return scrape_lightindustry(theater)
    if strategy == "veezi_sessions":
        return scrape_veezi_sessions(theater)
    raise ScrapeError(f"Unknown strategy: {strategy}")


def scrape_schema_events(theater: dict[str, Any]) -> list[Screening]:
    scrape_url = theater.get("scrape_url", theater["url"])
    html = _fetch_html(scrape_url)
    soup = BeautifulSoup(html, "html.parser")
    scripts = soup.select("script[type='application/ld+json']")

    screenings: list[Screening] = []
    for script in scripts:
        raw = script.string or script.text
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue

        nodes = payload if isinstance(payload, list) else [payload]
        for node in nodes:
            screenings.extend(_screenings_from_jsonld_node(node, theater))

    return screenings


def _screenings_from_jsonld_node(node: dict[str, Any], theater: dict[str, Any]) -> list[Screening]:
    result: list[Screening] = []
    node_type = node.get("@type")
    if isinstance(node_type, list):
        is_event = "Event" in node_type
    else:
        is_event = node_type == "Event"

    if is_event:
        movie_title = _extract_title(node)
        start_date = node.get("startDate")
        if movie_title and start_date:
            try:
                dt = date_parser.parse(start_date)
            except (ValueError, TypeError):
                return result
            listing_url = node.get("url") or theater.get("scrape_url", theater["url"])
            description = _clean_description_text(node.get("description"))
            result.append(
                Screening(
                    movie_title=movie_title,
                    theater_name=theater["name"],
                    neighborhood=theater["neighborhood"],
                    start_time=dt,
                    theater_url=theater["url"],
                    listing_url=listing_url,
                    description=description,
                    description_source=listing_url if description else None,
                )
            )

    for key in ("@graph", "itemListElement", "subEvent"):
        child = node.get(key)
        if isinstance(child, list):
            for child_node in child:
                if isinstance(child_node, dict):
                    result.extend(_screenings_from_jsonld_node(child_node, theater))
        elif isinstance(child, dict):
            result.extend(_screenings_from_jsonld_node(child, theater))

    return result


def _extract_title(event_node: dict[str, Any]) -> str | None:
    if event_node.get("name"):
        return str(event_node["name"]).strip()

    work = event_node.get("workFeatured")
    if isinstance(work, dict) and work.get("name"):
        return str(work["name"]).strip()

    return None


def scrape_html_list(theater: dict[str, Any]) -> list[Screening]:
    selectors = theater.get("selectors", {})
    required = ["listing", "title", "datetime"]
    for key in required:
        if key not in selectors:
            raise ScrapeError(f"Missing selector '{key}' for theater {theater['name']}")

    html = _fetch_html(theater["url"])
    soup = BeautifulSoup(html, "html.parser")

    listings = soup.select(selectors["listing"])
    result: list[Screening] = []

    for item in listings:
        title_el = item.select_one(selectors["title"])
        dt_el = item.select_one(selectors["datetime"])
        if not title_el or not dt_el:
            continue

        title = title_el.get_text(" ", strip=True)
        dt_text = dt_el.get_text(" ", strip=True)
        if not title or not dt_text:
            continue

        try:
            dt = date_parser.parse(dt_text, fuzzy=True)
        except (ValueError, TypeError):
            continue

        link = theater["url"]
        if selectors.get("link"):
            link_el = item.select_one(selectors["link"])
            if link_el and link_el.get("href"):
                link = requests.compat.urljoin(theater["url"], link_el.get("href"))

        item_description = _clean_description_text(
            item.select_one(selectors["description"]).get_text(" ", strip=True)
            if selectors.get("description") and item.select_one(selectors["description"])
            else None
        )
        result.append(
            Screening(
                movie_title=title,
                theater_name=theater["name"],
                neighborhood=theater["neighborhood"],
                start_time=dt,
                theater_url=theater["url"],
                listing_url=link,
                description=item_description,
                description_source=link if item_description else None,
            )
        )

    return result


def scrape_lowcinema(theater: dict[str, Any]) -> list[Screening]:
    scrape_url = theater.get("scrape_url", theater["url"])
    html = _fetch_html(scrape_url)
    soup = BeautifulSoup(html, "html.parser")
    descriptions_by_movie_url: dict[str, str | None] = {}
    screenings: list[Screening] = []
    for card in soup.select(".movie-card"):
        title_el = card.select_one(".movie-title")
        if not title_el:
            continue
        title = _clean_title(title_el.get_text(" ", strip=True))
        movie_link_el = card.select_one(".movie-title a[href]")
        movie_url = (
            requests.compat.urljoin(scrape_url, movie_link_el.get("href")) if movie_link_el and movie_link_el.get("href") else None
        )
        description = None
        if movie_url:
            if movie_url not in descriptions_by_movie_url:
                descriptions_by_movie_url[movie_url] = _extract_low_movie_description(movie_url)
            description = descriptions_by_movie_url[movie_url]
        for panel in card.select(".showtimes-panel"):
            date_el = panel.select_one("b")
            if not date_el:
                continue
            date_text = date_el.get_text(" ", strip=True).rstrip(":")
            for time_el in panel.select("a.showtime-link"):
                time_text = time_el.get_text(" ", strip=True)
                dt = _safe_parse_datetime(f"{date_text} {time_text}")
                if not dt:
                    continue
                href = time_el.get("href")
                listing_url = requests.compat.urljoin(scrape_url, href) if href else scrape_url
                screenings.append(
                    Screening(
                        movie_title=title,
                        theater_name=theater["name"],
                        neighborhood=theater["neighborhood"],
                        start_time=dt,
                        theater_url=theater["url"],
                        listing_url=listing_url,
                        description=description,
                        description_source=movie_url if description else None,
                    )
                )
    return screenings


def scrape_millennium(theater: dict[str, Any]) -> list[Screening]:
    scrape_url = theater.get("scrape_url", theater["url"])
    html = _fetch_html(scrape_url)
    soup = BeautifulSoup(html, "html.parser")
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]

    screenings: list[Screening] = []
    in_section = False
    pending_title: str | None = None
    pending_date: str | None = None
    for line in lines:
        if line.startswith("CURRENT + UPCOMING PROGRAMS"):
            in_section = True
            continue
        if not in_section:
            continue
        if line.startswith("The Millennium Film Workshop was founded"):
            break

        title_match = re.match(r"^(?P<date>\d{1,2}/\d{1,2})(?:\s*-\s*\d{1,2}/\d{1,2})?\s+(?P<title>.+)$", line)
        if title_match:
            pending_title = _clean_title(title_match.group("title"))
            pending_date = title_match.group("date")
            continue

        if not pending_title or not pending_date:
            continue
        time_match = re.search(r"(?i)(?:doors|films?)\s+(?P<time>\d{1,2}:\d{2}\s*[AP]M|\d{1,2}\s*[AP]M)", line)
        if time_match:
            dt = _safe_parse_datetime(f"{pending_date}/{datetime.now().year} {time_match.group('time')}")
            if not dt:
                continue
                screenings.append(
                    Screening(
                        movie_title=pending_title,
                    theater_name=theater["name"],
                    neighborhood=theater["neighborhood"],
                        start_time=dt,
                        theater_url=theater["url"],
                        listing_url=scrape_url,
                    )
                )
            pending_title = None
            pending_date = None
    return screenings


def scrape_uniondocs(theater: dict[str, Any]) -> list[Screening]:
    # UnionDocs exposes stable Event JSON-LD on /events.
    return scrape_schema_events(theater)


def scrape_lightindustry(theater: dict[str, Any]) -> list[Screening]:
    scrape_url = theater.get("scrape_url", theater["url"])
    html = _fetch_html(scrape_url)
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)

    screenings: list[Screening] = []
    default_time = theater.get("default_time", "7:30 PM")
    year = datetime.now().year
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    in_past = False
    for idx, line in enumerate(lines):
        if line.lower().startswith("past events"):
            in_past = True
            break
        if not re.match(r"^[A-Za-z]+\s+\d{1,2}$", line):
            continue
        if idx + 2 >= len(lines):
            continue
        if lines[idx + 1] != ":":
            continue
        title = _clean_title(lines[idx + 2])
        dt = _safe_parse_datetime(f"{line} {year} {default_time}")
        if not dt:
            continue
        screenings.append(
            Screening(
                movie_title=title,
                theater_name=theater["name"],
                neighborhood=theater["neighborhood"],
                start_time=dt,
                theater_url=theater["url"],
                listing_url=scrape_url,
            )
        )
    if in_past:
        # Nothing to do, used only as stop marker to avoid historical entries.
        pass
    return screenings


def scrape_veezi_sessions(theater: dict[str, Any]) -> list[Screening]:
    scrape_url = theater.get("scrape_url", theater["url"])
    html = _fetch_html(scrape_url)
    soup = BeautifulSoup(html, "html.parser")

    screenings: list[Screening] = []
    year = datetime.now().year
    for film in soup.select(".film"):
        title_el = film.select_one("h3.title")
        if not title_el:
            continue
        title = _clean_title(title_el.get_text(" ", strip=True))
        description_el = film.select_one(".film-desc")
        description = _clean_description_text(description_el.get_text(" ", strip=True) if description_el else None)
        for date_container in film.select(".date-container"):
            date_el = date_container.select_one("h4.date")
            if not date_el:
                continue
            date_text = date_el.get_text(" ", strip=True).replace(",", "")
            for time_el in date_container.select(".session-times li a time"):
                time_text = time_el.get_text(" ", strip=True)
                if not time_text:
                    continue
                dt = _safe_parse_datetime(f"{date_text} {year} {time_text}")
                if not dt:
                    continue
                link_el = time_el.find_parent("a")
                href = link_el.get("href") if link_el else None
                listing_url = requests.compat.urljoin(scrape_url, href) if href else scrape_url
                screenings.append(
                    Screening(
                        movie_title=title,
                        theater_name=theater["name"],
                        neighborhood=theater["neighborhood"],
                        start_time=dt,
                        theater_url=theater["url"],
                        listing_url=listing_url,
                        description=description,
                        description_source=scrape_url if description else None,
                    )
                )
    return screenings


def _safe_parse_datetime(value: str) -> datetime | None:
    try:
        return date_parser.parse(value, fuzzy=True)
    except (ValueError, TypeError):
        return None


def _clean_title(raw: str) -> str:
    return " ".join(raw.replace("—", "-").split()).strip(" -")


def _clean_description_text(raw: Any) -> str | None:
    if raw is None:
        return None
    text = BeautifulSoup(html.unescape(str(raw)), "html.parser").get_text(" ", strip=True)
    normalized = " ".join(text.split())
    return normalized if normalized else None


def _extract_low_movie_description(movie_url: str) -> str | None:
    try:
        html_doc = _fetch_html(movie_url)
    except requests.RequestException:
        return None
    soup = BeautifulSoup(html_doc, "html.parser")
    candidate = soup.select_one(".movie-description")
    if candidate:
        return _clean_description_text(candidate.get_text(" ", strip=True))
    fallback = soup.select_one(".description")
    if fallback:
        return _clean_description_text(fallback.get_text(" ", strip=True))
    return None

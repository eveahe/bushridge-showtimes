from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from requests.exceptions import RequestException

from movie_site.db import init_db, replace_screenings, upsert_movie
from movie_site.scrapers.descriptions import get_movie_description
from movie_site.scrapers.theater_scrapers import scrape_theater

THEATERS_PATH = Path("data/theaters.json")


def run_scrape() -> dict[str, int]:
    init_db()

    theaters = json.loads(THEATERS_PATH.read_text(encoding="utf-8"))

    now_iso = datetime.now(timezone.utc).isoformat()
    screenings_rows: list[dict] = []
    unique_titles: set[str] = set()
    seen_screenings: set[tuple[str, str, str]] = set()
    theater_descriptions: dict[str, tuple[str, str]] = {}
    failed_theaters = 0

    for theater in theaters:
        try:
            screenings = scrape_theater(theater)
        except Exception as exc:  # noqa: BLE001
            failed_theaters += 1
            print(f"[warn] failed to scrape {theater.get('name', 'unknown')}: {exc}")
            continue

        for screening in screenings:
            key = (
                screening.movie_title,
                screening.theater_name,
                screening.start_time.isoformat(),
            )
            if key in seen_screenings:
                continue
            seen_screenings.add(key)
            unique_titles.add(screening.movie_title)
            if screening.description:
                source = screening.description_source or screening.listing_url
                previous = theater_descriptions.get(screening.movie_title)
                if previous is None or len(screening.description) > len(previous[0]):
                    theater_descriptions[screening.movie_title] = (screening.description, source)
            screenings_rows.append(
                {
                    "movie_title": screening.movie_title,
                    "theater_name": screening.theater_name,
                    "neighborhood": screening.neighborhood,
                    "start_time": screening.start_time.isoformat(),
                    "theater_url": screening.theater_url,
                    "listing_url": screening.listing_url,
                    "scraped_at": now_iso,
                }
            )

    replace_screenings(screenings_rows)

    enriched = 0
    description_lookup_failures = 0
    wikipedia_rate_limited = False
    for title in sorted(unique_titles):
        if title in theater_descriptions:
            description, source = theater_descriptions[title]
        else:
            description, source = None, None
            if not wikipedia_rate_limited:
                try:
                    description, source = get_movie_description(title)
                except RequestException as exc:
                    description_lookup_failures += 1
                    status = exc.response.status_code if exc.response is not None else None
                    if status == 429:
                        wikipedia_rate_limited = True
                        print("[warn] Wikipedia rate limit reached; skipping Wikipedia for the rest of this run.")
                    else:
                        reason = f"HTTP {status}" if status is not None else type(exc).__name__
                        print(f"[warn] Wikipedia description unavailable for {title!r}: {reason}")
        upsert_movie(title, description, source, now_iso)
        if description:
            enriched += 1

    return {
        "theaters": len(theaters),
        "theaters_failed": failed_theaters,
        "screenings": len(screenings_rows),
        "movies": len(unique_titles),
        "descriptions": enriched,
        "description_lookup_failures": description_lookup_failures,
    }

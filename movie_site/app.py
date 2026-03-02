from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from flask import Flask, render_template

from movie_site.db import get_last_scrape_at, get_listing_rows, init_db

app = Flask(__name__)


def _to_human_time(value: str) -> str:
    dt = datetime.fromisoformat(value)
    return dt.strftime("%a, %b %d, %Y at %-I:%M %p")


def _to_local_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt.astimezone()


def _is_upcoming(value: str) -> bool:
    dt = _to_local_dt(value)
    return dt >= datetime.now().astimezone()


def _source_type(description_source: str) -> str:
    if not description_source:
        return "none"
    if "wikipedia.org" in description_source or "imdb.com" in description_source:
        return "external"
    return "theater"


@app.route("/")
def index():
    init_db()
    rows = get_listing_rows()
    last_scrape_at = get_last_scrape_at()

    grouped = defaultdict(
        lambda: {
            "description": "",
            "description_source": "",
            "screenings": [],
        }
    )
    theater_names: set[str] = set()

    for row in rows:
        if not _is_upcoming(row["start_time"]):
            continue
        item = grouped[row["movie_title"]]
        item["description"] = row["description"]
        item["description_source"] = row["description_source"]
        iso_time = datetime.fromisoformat(row["start_time"]).isoformat()
        theater_names.add(row["theater_name"])
        item["screenings"].append(
            {
                "theater_name": row["theater_name"],
                "neighborhood": row["neighborhood"],
                "time": _to_human_time(row["start_time"]),
                "iso_time": iso_time,
                "date_key": iso_time[:10],
                "theater_url": row["theater_url"],
                "listing_url": row["listing_url"],
            }
        )

    movies = [
        {
            "title": title,
            "description": data["description"],
            "description_source": data["description_source"],
            "source_type": _source_type(data["description_source"]),
            "screenings": data["screenings"],
            "theaters": sorted({show["theater_name"] for show in data["screenings"]}),
            "next_time": min(show["iso_time"] for show in data["screenings"]),
        }
        for title, data in grouped.items()
        if data["screenings"]
    ]
    movies.sort(key=lambda m: m["next_time"])

    last_updated_label = None
    if last_scrape_at:
        try:
            dt = datetime.fromisoformat(last_scrape_at)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            last_updated_label = dt.astimezone().strftime("%a, %b %d at %-I:%M %p %Z")
        except ValueError:
            last_updated_label = last_scrape_at

    return render_template(
        "index.html",
        movies=movies,
        theater_names=sorted(theater_names),
        last_updated_label=last_updated_label,
    )

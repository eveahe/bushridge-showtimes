from __future__ import annotations

import requests

WIKI_SEARCH = "https://en.wikipedia.org/w/rest.php/v1/search/title"
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
USER_AGENT = "MovieListingsBot/1.0 (local project)"


def get_movie_description(title: str) -> tuple[str | None, str | None]:
    search = requests.get(
        WIKI_SEARCH,
        params={"q": f"{title} film", "limit": 5},
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    search.raise_for_status()

    search_result = search.json()
    pages = search_result.get("pages") if isinstance(search_result, dict) else None
    if not isinstance(pages, list) or not pages or not isinstance(pages[0], dict):
        return None, None

    page_title = pages[0].get("title")
    if not isinstance(page_title, str) or not page_title:
        return None, None

    summary_resp = requests.get(
        WIKI_SUMMARY.format(title=page_title.replace(" ", "_")),
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    summary_resp.raise_for_status()

    summary_result = summary_resp.json()
    summary = summary_result.get("extract") if isinstance(summary_result, dict) else None
    if not isinstance(summary, str) or not summary.strip():
        return None, None
    source = f"https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
    return summary, source

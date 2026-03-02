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

    pages = search.json().get("pages", [])
    if not pages:
        return None, None

    page_title = pages[0].get("title")
    if not page_title:
        return None, None

    summary_resp = requests.get(
        WIKI_SUMMARY.format(title=page_title.replace(" ", "_")),
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    if summary_resp.status_code != 200:
        return None, None

    summary = summary_resp.json().get("extract")
    source = f"https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
    return summary, source

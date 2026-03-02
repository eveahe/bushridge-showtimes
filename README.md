# Bushridge Showtimes

A local movie listings site for Bushwick (Brooklyn) and Ridgewood (Queens), shared with friends.

The app:
- Scrapes configured theater sites for showtimes
- Consolidates listings into a single local database
- Enriches movies with descriptions from Wikipedia
- Serves a web UI with movie title, description, dates/times, theater, and source link

## Quickstart

1. Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure theaters in `data/theaters.json`.

3. Run one scrape:

```bash
python scripts/run_scrape.py
```

4. Start the site:

```bash
python scripts/run_web.py
```

5. Open [http://127.0.0.1:5000](http://127.0.0.1:5000)

## Weekly scraping options

- Built-in scheduler:

```bash
python scripts/run_scheduler.py
```

- Or run weekly via cron (recommended for production):

```cron
0 7 * * 1 cd /Users/eveahearn/Documents/Movie\ Site && /usr/bin/python3 scripts/run_scrape.py
```

## Render deployment

This repo includes `render.yaml` with:
- A Flask web service
- A weekly cron scraper (Thursday at 15:00 UTC)
- A managed Postgres database

### Deploy steps

1. Push this project to GitHub.
2. In Render, create a **Blueprint** and point it at the repo.
3. Render will create:
   - `bushridge-showtimes-web`
   - `bushridge-showtimes-weekly-scrape`
   - `bushridge-showtimes-db`
4. After first deploy, run the cron job manually once (Render dashboard) to seed listings immediately.

### Database behavior

- In production on Render, `DATABASE_URL` is set automatically and the app uses Postgres.
- Locally, if `DATABASE_URL` is not set, the app uses SQLite at `data/listings.db`.

## Theater scraper strategies

`data/theaters.json` supports multiple strategies:

- `schema_event`: parses JSON-LD Event blocks (common on theater websites)
- `html_list`: generic CSS selector scraping for simpler pages
- `lowcinema_text`: parses Low Cinema ticket text blocks with grouped showtimes
- `millennium_text`: parses Millennium calendar text blocks with event datetime ranges
- `uniondocs_events`: parses UnionDocs events feed links with embedded date/time
- `lightindustry_calendar`: parses Light Industry calendar date/title lines
- `veezi_sessions`: parses Veezi session pages (used by Syndicated ticketing)

For each theater, provide:
- name
- neighborhood
- url
- strategy
- optional `scrape_url` if listings live on a sub-page
- parsing selectors/options (strategy-specific)

## Notes

- Description priority: theater website first, then Wikipedia fallback if theater description is unavailable.
- If a movie cannot be matched by either source, the description is left blank.

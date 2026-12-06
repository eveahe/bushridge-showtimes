import io
import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from requests import Response, Timeout

from movie_site import db, pipeline
from movie_site.app import app
from movie_site.models import Screening
from movie_site.scrapers.descriptions import WIKI_SEARCH, WIKI_SUMMARY


ENTRYPOINT = Path(__file__).resolve().parents[1] / "scripts" / "run_scrape.py"


def response(status, payload=None):
    result = Response()
    result.status_code = status
    result._content = json.dumps(payload).encode()
    result.url = WIKI_SEARCH
    return result


def screening(title, description=None):
    return Screening(
        movie_title=title,
        theater_name="Test Cinema",
        neighborhood="Ridgewood",
        start_time=datetime.now(timezone.utc) + timedelta(days=1),
        theater_url="https://example.com/",
        listing_url="https://example.com/screening",
        description=description,
    )


class DescriptionResilienceTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder)
        theaters_path = path / "theaters.json"
        theaters_path.write_text(json.dumps([{"name": "Test Cinema"}]))
        self.enterContext(patch.object(db, "IS_POSTGRES", False))
        self.enterContext(patch.object(db, "DB_PATH", path / "listings.db"))
        self.enterContext(patch.object(pipeline, "THEATERS_PATH", theaters_path))
        db.init_db()

    def test_search_rate_limit_completes_cli_and_shows_listings(self):
        db.upsert_movie("A Cached Film", "Keep this description.", "https://example.com/source", "2026-01-01")
        rows = [
            screening("A Cached Film"),
            screening("B Unenriched Film"),
            screening("C Theater Film", "Provided by the theater."),
        ]
        with (
            patch.object(pipeline, "scrape_theater", return_value=rows),
            patch("movie_site.scrapers.descriptions.requests.get", return_value=response(429)) as wiki,
            redirect_stdout(io.StringIO()) as output,
        ):
            runpy.run_path(str(ENTRYPOINT), run_name="__main__")

        wiki.assert_called_once()
        self.assertIn("Scrape complete", output.getvalue())
        self.assertIn("description_lookup_failures: 1", output.getvalue())
        self.assertEqual(db.get_listing_rows()[0]["description_source"], "https://example.com/source")
        page = app.test_client().get("/")
        self.assertEqual(page.status_code, 200)
        for content in ["A Cached Film", "Keep this description.", "B Unenriched Film", "Provided by the theater."]:
            self.assertIn(content, page.get_data(as_text=True))

    def test_summary_rate_limit_stops_additional_requests(self):
        rows = [screening("A Film"), screening("B Film")]
        responses = [response(200, {"pages": [{"title": "A Film"}]}), response(429)]
        with (
            patch.object(pipeline, "scrape_theater", return_value=rows),
            patch("movie_site.scrapers.descriptions.requests.get", side_effect=responses) as wiki,
            redirect_stdout(io.StringIO()),
        ):
            stats = pipeline.run_scrape()

        self.assertEqual(wiki.call_count, 2)
        self.assertEqual(wiki.call_args_list[1].args[0], WIKI_SUMMARY.format(title="A_Film"))
        self.assertEqual(stats["screenings"], 2)
        self.assertEqual(stats["description_lookup_failures"], 1)

    def test_timeout_does_not_block_other_descriptions(self):
        rows = [screening("A Film"), screening("B Film")]
        responses = [
            Timeout("temporarily unavailable"),
            response(200, {"pages": [{"title": "B Film"}]}),
            response(200, {"extract": "It worked."}),
        ]
        with (
            patch.object(pipeline, "scrape_theater", return_value=rows),
            patch("movie_site.scrapers.descriptions.requests.get", side_effect=responses) as wiki,
            redirect_stdout(io.StringIO()),
        ):
            stats = pipeline.run_scrape()

        self.assertEqual(wiki.call_count, 3)
        self.assertEqual(stats["descriptions"], 1)
        self.assertIn("It worked.", app.test_client().get("/").get_data(as_text=True))

    def test_core_database_error_propagates(self):
        with (
            patch.object(pipeline, "scrape_theater", return_value=[screening("A Film")]),
            patch.object(pipeline, "replace_screenings", side_effect=RuntimeError("write failed")),
            patch("movie_site.scrapers.descriptions.requests.get") as wiki,
        ):
            with self.assertRaisesRegex(RuntimeError, "write failed"):
                pipeline.run_scrape()
        wiki.assert_not_called()

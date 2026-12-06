from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path("data/listings.db")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
IS_POSTGRES = DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - only relevant when Postgres deps are missing locally
    psycopg2 = None
    RealDictCursor = None


@contextmanager
def get_conn():
    if IS_POSTGRES:
        if psycopg2 is None:
            raise RuntimeError("DATABASE_URL is set but psycopg2 is not installed.")
        dsn = DATABASE_URL.replace("postgres://", "postgresql://", 1)
        conn = psycopg2.connect(dsn)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
    else:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    if not IS_POSTGRES:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        if IS_POSTGRES:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS movies (
                        id SERIAL PRIMARY KEY,
                        title TEXT UNIQUE NOT NULL,
                        description TEXT,
                        description_source TEXT,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS screenings (
                        id SERIAL PRIMARY KEY,
                        movie_title TEXT NOT NULL,
                        theater_name TEXT NOT NULL,
                        neighborhood TEXT NOT NULL,
                        start_time TEXT NOT NULL,
                        theater_url TEXT NOT NULL,
                        listing_url TEXT NOT NULL,
                        scraped_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute("CREATE INDEX IF NOT EXISTS idx_screenings_start_time ON screenings(start_time)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_screenings_title ON screenings(movie_title)")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS movies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT UNIQUE NOT NULL,
                    description TEXT,
                    description_source TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS screenings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    movie_title TEXT NOT NULL,
                    theater_name TEXT NOT NULL,
                    neighborhood TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    theater_url TEXT NOT NULL,
                    listing_url TEXT NOT NULL,
                    scraped_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_screenings_start_time ON screenings(start_time)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_screenings_title ON screenings(movie_title)")


def replace_screenings(rows: list[dict]) -> None:
    with get_conn() as conn:
        values = [
            (
                row["movie_title"],
                row["theater_name"],
                row["neighborhood"],
                row["start_time"],
                row["theater_url"],
                row["listing_url"],
                row["scraped_at"],
            )
            for row in rows
        ]
        if IS_POSTGRES:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM screenings")
                cur.executemany(
                    """
                    INSERT INTO screenings (
                        movie_title,
                        theater_name,
                        neighborhood,
                        start_time,
                        theater_url,
                        listing_url,
                        scraped_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    values,
                )
        else:
            conn.execute("DELETE FROM screenings")
            conn.executemany(
                """
                INSERT INTO screenings (
                    movie_title,
                    theater_name,
                    neighborhood,
                    start_time,
                    theater_url,
                    listing_url,
                    scraped_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )


def upsert_movie(title: str, description: str | None, source: str | None, updated_at: str) -> None:
    with get_conn() as conn:
        sql = """
            INSERT INTO movies (title, description, description_source, updated_at)
            VALUES ({a}, {b}, {c}, {d})
            ON CONFLICT(title) DO UPDATE SET
                description=COALESCE(excluded.description, movies.description),
                description_source=CASE WHEN excluded.description IS NOT NULL
                    THEN excluded.description_source ELSE movies.description_source END,
                updated_at=excluded.updated_at
        """
        if IS_POSTGRES:
            with conn.cursor() as cur:
                cur.execute(sql.format(a="%s", b="%s", c="%s", d="%s"), (title, description, source, updated_at))
        else:
            conn.execute(sql.format(a="?", b="?", c="?", d="?"), (title, description, source, updated_at))


def get_listing_rows():
    with get_conn() as conn:
        query = """
            SELECT
                s.movie_title,
                COALESCE(m.description, '') AS description,
                COALESCE(m.description_source, '') AS description_source,
                s.theater_name,
                s.neighborhood,
                s.start_time,
                s.theater_url,
                s.listing_url
            FROM screenings s
            LEFT JOIN movies m ON m.title = s.movie_title
            ORDER BY s.start_time ASC, s.movie_title ASC
        """
        if IS_POSTGRES:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query)
                return cur.fetchall()
        return conn.execute(query).fetchall()


def get_last_scrape_at() -> str | None:
    with get_conn() as conn:
        query = "SELECT MAX(scraped_at) AS last_scrape_at FROM screenings"
        if IS_POSTGRES:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query)
                row = cur.fetchone()
                return row["last_scrape_at"] if row else None
        row = conn.execute(query).fetchone()
        return row["last_scrape_at"] if row else None

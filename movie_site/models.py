from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Screening:
    movie_title: str
    theater_name: str
    neighborhood: str
    start_time: datetime
    theater_url: str
    listing_url: str
    description: Optional[str] = None
    description_source: Optional[str] = None


@dataclass
class MovieRecord:
    title: str
    description: Optional[str] = None
    description_source: Optional[str] = None

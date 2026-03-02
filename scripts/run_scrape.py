from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from movie_site.pipeline import run_scrape


if __name__ == "__main__":
    stats = run_scrape()
    print("Scrape complete")
    for key, value in stats.items():
        print(f"{key}: {value}")

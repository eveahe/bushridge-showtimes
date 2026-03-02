from apscheduler.schedulers.blocking import BlockingScheduler
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from movie_site.pipeline import run_scrape


sched = BlockingScheduler(timezone="America/New_York")


@sched.scheduled_job("cron", day_of_week="mon", hour=7, minute=0)
def weekly_scrape():
    stats = run_scrape()
    print("Weekly scrape complete", stats)


if __name__ == "__main__":
    print("Scheduler started. Weekly scrape set for Monday 7:00 AM ET.")
    sched.start()

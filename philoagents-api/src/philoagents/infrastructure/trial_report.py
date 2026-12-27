"""Read-only daily trial report. Run inside the API container."""

import argparse
import json
from datetime import date, datetime, time, timedelta

from .analytics import collection
from .trial_stats import TZ, summarize_day as summarize


def main():
    parser = argparse.ArgumentParser()
    today = datetime.now(TZ).date()
    parser.add_argument(
        "day", type=date.fromisoformat, nargs="?", default=today - timedelta(days=2)
    )
    target = parser.parse_args().day
    if not today - timedelta(days=29) <= target <= today:
        parser.error("Choose a day within the last 30 days")
    start = datetime.combine(target, time.min, TZ)
    rows = collection().find(
        {"at": {"$gte": start, "$lt": start + timedelta(days=2)}}, {"_id": 0}
    )
    print(json.dumps(summarize(rows, target, today), indent=2))


if __name__ == "__main__":
    main()

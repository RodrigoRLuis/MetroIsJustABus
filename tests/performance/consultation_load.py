"""Load measurement of the eight consultation reads (NFR-PRF-01, NFR-PRF-05; TD-009 of
add-passenger-consultation, TD-008 of add-rolling-trip-generation). Standard library only; run
by `make test-performance` against the
compose stack seeded with testsupport.consultation_volume, never against a deployed environment.

Ten workers send the reads in an even, shuffled mix, with ids taken from listLines and getLine.
After a warm-up, each request's time and status are recorded. The script prints the count, median
and 95th percentile per read, and exits 1 if any p95 is above 200 ms (the web's per-attempt
consultation timeout, stricter than NFR-PRF-01's 500 ms) or any response is not 200.

    python tests/performance/consultation_load.py [--base-url http://localhost:8000]
"""

import argparse
import json
import random
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

WORKERS = 10
WARM_UP_PER_READ = 20
REQUESTS_PER_READ = 300
BUDGET_MS = 200.0
REQUEST_TIMEOUT_SECONDS = 5
DAYS = 90
# The projected read (TD-008 of add-rolling-trip-generation): 31 days of one line from the day after
# the 7-day rolling window, none of them stored, one page of 100.
PROJECTED_FIRST_DAY = 7
PROJECTED_DAYS = 31


def get_json(base_url: str, path: str) -> dict:
    with urllib.request.urlopen(base_url + path, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.load(response)


def requests(base_url: str, count: int, rng: random.Random) -> list[tuple[str, str]]:
    """`count` (read, path) pairs for each of the eight reads, shuffled."""
    line_ids = [line["line_id"] for line in get_json(base_url, "/api/v1/lines")["items"]]
    if not line_ids:
        sys.exit("No lines to read: seed the nominal volume first (make test-performance).")
    stop_ids = sorted({
        stop["stop_id"]
        for line_id in line_ids
        for stop in get_json(base_url, f"/api/v1/lines/{line_id}")["stops"]
    })
    today = datetime.now(ZoneInfo("Europe/Lisbon")).date()

    def paths(index: int) -> dict[str, str]:
        line_id = line_ids[index % len(line_ids)]
        stop_id = stop_ids[index % len(stop_ids)]
        day = today + timedelta(days=index % DAYS)
        flt = f"stop_id={stop_id}" if index % 2 else f"line_id={line_id}"
        return {
            "listLines": "/api/v1/lines",
            "getLine": f"/api/v1/lines/{line_id}",
            "listStops": f"/api/v1/stops?name=stop%20{index % 40:02d}",
            "getStop": f"/api/v1/stops/{stop_id}",
            "getLineTimetable": f"/api/v1/lines/{line_id}/timetable?date={day.isoformat()}",
            "listStopDepartures": f"/api/v1/stops/{stop_id}/departures",
            "listDisruptions": f"/api/v1/disruptions?{flt}",
            "listTripsProjected": (
                f"/api/v1/trips?line_id={line_id}&include_projected=true&limit=100"
                f"&service_day_from={(today + timedelta(days=PROJECTED_FIRST_DAY)).isoformat()}"
                "&service_day_to="
                f"{(today + timedelta(days=PROJECTED_FIRST_DAY + PROJECTED_DAYS - 1)).isoformat()}"
            ),
        }

    pairs = [pair for index in range(count) for pair in paths(index).items()]
    rng.shuffle(pairs)
    return pairs


def timed(base_url: str, request: tuple[str, str]) -> tuple[str, int, float]:
    read, path = request
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(base_url + path, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    except (urllib.error.URLError, TimeoutError):
        status = 0
    return read, status, (time.perf_counter() - started) * 1000


def p95(samples: list[float]) -> float:
    return statistics.quantiles(samples, n=20, method="inclusive")[18]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--requests-per-read", type=int, default=REQUESTS_PER_READ)
    base_url = parser.parse_args().base_url.rstrip("/")
    count = parser.parse_args().requests_per_read
    rng = random.Random(7)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(lambda request: timed(base_url, request),
                      requests(base_url, WARM_UP_PER_READ, rng)))
        results = list(pool.map(lambda request: timed(base_url, request),
                                requests(base_url, count, rng)))

    times: dict[str, list[float]] = defaultdict(list)
    failures: dict[str, int] = defaultdict(int)
    for read, status, elapsed in results:
        times[read].append(elapsed)
        failures[read] += status != 200

    failed = False
    print(f"{WORKERS} workers, {count} requests per read, budget p95 <= {BUDGET_MS:.0f} ms")
    print(f"{'read':<20} {'count':>6} {'non-200':>8} {'median ms':>10} {'p95 ms':>8}")
    for read, samples in times.items():
        late = p95(samples) > BUDGET_MS
        failed |= late or failures[read] > 0
        print(f"{read:<20} {len(samples):>6} {failures[read]:>8} "
              f"{statistics.median(samples):>10.1f} {p95(samples):>8.1f}{'  OVER' if late else ''}")
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

"""Local route-handler benchmark. Example from the project directory:

    python tests/benchmark_pricing.py data/rappen.db --days 90

Use a checkpointed database. Only public web prices are read, with SQLite in immutable
mode. All generated shopping lists and repeated snapshots live in a temporary database.
The timings exclude HTTP transport, authentication and browser rendering.
"""

import argparse
import os
import random
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


def median_ms(fn):
    fn()
    values = []
    for _ in range(5):
        begin = perf_counter()
        fn()
        values.append((perf_counter() - begin) * 1000)
    return round(median(values), 1)


def public_rows(source):
    uri = source.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT shop,name,cents,quantity,unit,observed,valid_from,valid_to,source,promo,
                   condition,regular,url,image FROM prices WHERE source='web' AND id IN (
                SELECT id FROM (SELECT id,max(observed) FROM prices WHERE source='web'
                GROUP BY shop,name,quantity,unit,url,ifnull(condition,'')))
            ORDER BY id""")
        return [dict(row) for row in rows]


def run(folder, source, days):
    os.environ.update(RAPPEN_AUTO="0", RAPPEN_DATA=folder)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import app
    import config
    import prices
    import storage

    if config.DATA != Path(folder):
        raise RuntimeError("Start the benchmark in a separate Python process.")
    rows = public_rows(source)
    if not rows:
        raise ValueError("No public web prices found.")
    storage.init()
    observations = [date.fromisoformat(row["observed"]) for row in rows]
    with storage.db() as conn:
        for offset in range(days):
            for row, observed in zip(rows, observations):
                row["observed"] = (observed - timedelta(days=offset)).isoformat()
            storage.insert_prices(conn, rows)
    print(f"{len(rows)} web offers, {len(rows) * days} simulated observations")
    offers = storage.records()
    pool = [
        (o["name"], o["quantity"], o["unit"]) for o in offers if prices.status(o, config.today()) == "current"
    ]
    rng = random.Random(444)
    sample = rng.sample(pool, min(len(pool), 120))
    fixture = list(storage.SAMPLE) + sample + [(f"Test {i}", 1, "kg") for i in range(140 - len(sample))]
    print(f"Latest prices {median_ms(storage.records)} ms")
    for count in (10, 50, 150):
        with storage.db() as conn:
            conn.execute("DELETE FROM items WHERE list='sample'")
            conn.executemany(
                "INSERT INTO items(list,name,quantity,unit) VALUES ('sample',?,?,?)", fixture[:count]
            )
        items = storage.items("sample")
        print(
            f"{count} items, plan {median_ms(lambda items=items: prices.plan(items, offers))} ms, "
            f"/api/state handler {median_ms(app.index_data)} ms"
        )
    milk = {"name": "Milch", "unit": "l", "quantity": 1}
    elapsed = median_ms(lambda: prices.history(milk, storage.records(days, milk), days))
    print(f"Milk history including database read {elapsed} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--days", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.days <= 365:
        parser.error("Choose 1–365 days.")
    with TemporaryDirectory(prefix="rappen-perf-") as temporary:
        run(temporary, args.source, args.days)

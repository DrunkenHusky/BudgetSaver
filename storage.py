"""Single-household, local SQLite storage shared by the UI, MCP and scheduler."""

import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta

import config
from config import SHOPS, now, today
from prices import offer, status

SAMPLE = [
    ("Bananen", 1, "kg"),
    ("Tomaten", 1, "kg"),
    ("Vollmilch", 3, "l"),
    ("Butter", 250, "g"),
    ("Eier", 10, "Stk"),
    ("Gurken", 1, "Stk"),
    ("Kartoffeln", 2, "kg"),
    ("Äpfel", 1, "kg"),
    ("Rüebli", 1, "kg"),
    ("Mozzarella", 250, "g"),
]
DEFAULTS = dict(active="sample", limit=2, fee=0, enabled=list(SHOPS))
LISTS = {"sample": "Wocheneinkauf", "own": "Meine Liste", "orbit": "Orbit"}


@contextmanager
def db():
    conn = sqlite3.connect(config.DATA / "rappen.db", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, list TEXT, name TEXT, quantity REAL, unit TEXT,
            done INTEGER DEFAULT 0, remote TEXT, UNIQUE(list,remote));
        CREATE TABLE IF NOT EXISTS imports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT, kind TEXT, observed TEXT, created TEXT, count INTEGER);
        CREATE TABLE IF NOT EXISTS prices (
            id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT, name TEXT, cents INTEGER, quantity REAL, unit TEXT,
            observed TEXT, valid_from TEXT, valid_to TEXT, source TEXT, promo INTEGER,
            condition TEXT, regular INTEGER, url TEXT, image TEXT, batch INTEGER);
        CREATE INDEX IF NOT EXISTS product_names ON prices(name);
        CREATE INDEX IF NOT EXISTS chronology ON prices(observed);
        CREATE UNIQUE INDEX IF NOT EXISTS snapshots ON prices(
            shop,name,quantity,unit,url,ifnull(condition,''),observed) WHERE source='web';
        CREATE INDEX IF NOT EXISTS import_names ON prices(name) WHERE source!='web';
        CREATE TABLE IF NOT EXISTS web_products (
            shop TEXT, name TEXT, quantity REAL, unit TEXT, url TEXT, condition TEXT,
            PRIMARY KEY(shop,name,quantity,unit,url,condition)
        ) WITHOUT ROWID;
        CREATE TRIGGER IF NOT EXISTS index_web_product AFTER INSERT ON prices WHEN NEW.source='web'
        BEGIN
            INSERT INTO web_products VALUES(NEW.shop, NEW.name, NEW.quantity, NEW.unit,
                                            NEW.url, ifnull(NEW.condition,'')) ON CONFLICT DO NOTHING;
        END;
        CREATE TRIGGER IF NOT EXISTS reindex_web_product
        AFTER UPDATE OF shop,name,quantity,unit,url,condition,source ON prices WHEN NEW.source='web'
        BEGIN
            INSERT INTO web_products VALUES(NEW.shop, NEW.name, NEW.quantity, NEW.unit,
                                            NEW.url, ifnull(NEW.condition,'')) ON CONFLICT DO NOTHING;
        END;
        CREATE INDEX IF NOT EXISTS price_validity ON prices(valid_to) WHERE valid_to IS NOT NULL;
        CREATE INDEX IF NOT EXISTS receipt_dates ON prices(observed, id) WHERE source='receipt';
        CREATE TABLE IF NOT EXISTS receipt_totals (
            batch INTEGER PRIMARY KEY, cents INTEGER NOT NULL CHECK(cents > 0));
        CREATE TRIGGER IF NOT EXISTS forget_receipt_total AFTER DELETE ON imports
        BEGIN
            DELETE FROM receipt_totals WHERE batch=OLD.id;
        END;
        CREATE TABLE IF NOT EXISTS coach_categories (
            shop TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL,
            PRIMARY KEY(shop, name)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS coach_rules (
            id INTEGER PRIMARY KEY, target TEXT NOT NULL, ceiling INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS semantic_cache (
            k TEXT PRIMARY KEY, v BLOB NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS delivery_cache (
            key TEXT PRIMARY KEY, stamp TEXT NOT NULL, products TEXT NOT NULL, error TEXT);
        CREATE TABLE IF NOT EXISTS runs (shop TEXT PRIMARY KEY, attempted TEXT, success TEXT, count INTEGER,error TEXT);
        """)
        # Backfill only product identities on upgrade. Prices and dates always come from the live rows.
        if not c.execute("SELECT 1 FROM web_products LIMIT 1").fetchone():
            c.execute("""INSERT INTO web_products
                SELECT DISTINCT shop,name,quantity,unit,url,ifnull(condition,'')
                FROM prices WHERE source='web'""")
        if not c.execute("SELECT 1 FROM settings WHERE key='config'").fetchone():
            c.execute("INSERT INTO settings VALUES ('config',?)", (json.dumps(DEFAULTS),))
            seed(c)


def seed(c):
    c.execute("DELETE FROM items WHERE list='sample'")
    c.executemany("INSERT INTO items(list,name,quantity,unit) VALUES ('sample',?,?,?)", SAMPLE)


def settings(key="config", default=None):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default


def save(key, value):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))


def items(group=None):
    group = group or settings()["active"]
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT id,name,quantity,unit,done FROM items WHERE list=? ORDER BY id", (group,)
            )
        ]


def replace_orbit(rows):
    # Preserve local tick marks without transmitting a single write to Orbit.
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        old = {r["remote"]: r for r in c.execute("SELECT * FROM items WHERE list='orbit'")}
        for row in rows:
            prior = old.pop(row["remote"], None)
            if prior:
                if (prior["name"], prior["quantity"], prior["unit"]) != (
                    row["name"],
                    row["quantity"],
                    row["unit"],
                ):
                    c.execute(
                        "UPDATE items SET name=:name,quantity=:quantity,unit=:unit,done=0 WHERE id=:id",
                        dict(row, id=prior["id"]),
                    )
            else:
                c.execute(
                    "INSERT INTO items(list,name,quantity,unit,remote) VALUES ('orbit',:name,:quantity,:unit,:remote)",
                    row,
                )
        c.executemany("DELETE FROM items WHERE id=?", [(r["id"],) for r in old.values()])


def insert_prices(c, rows, batch=None):
    if not rows:
        return
    keys = ",".join(rows[0])
    vals = ",".join(":" + k for k in rows[0])
    c.executemany(
        f"INSERT OR REPLACE INTO prices({keys},batch) VALUES ({vals},:batch)",
        [dict(r, batch=batch) for r in rows],
    )


def store_web(shop, raw, partial=False, *, warning=None):
    rows = []
    for r in raw:
        try:
            rows.append(offer(r, shop))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if not rows:
        raise ValueError("Keine überprüfbaren Preise.")
    stamp = now().isoformat(timespec="seconds")
    with db() as c:
        insert_prices(c, rows)
        if not partial:
            c.execute(
                "INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)", (shop, stamp, stamp, len(rows), warning)
            )
    return len(rows)


def failure(shop, message):
    with db() as c:
        c.execute(
            """INSERT INTO runs(shop,attempted,count,error) VALUES(?,?,0,?)
                     ON CONFLICT(shop) DO UPDATE SET attempted=excluded.attempted,error=excluded.error""",
            (shop, now().isoformat(timespec="seconds"), message),
        )


def register(shop, kind, observed, rows, *, receipt_total=None):
    with db() as c:
        rid = c.execute(
            "INSERT INTO imports(shop,kind,observed,created,count) VALUES(?,?,?,?,?)",
            (shop, kind, observed, now().isoformat(timespec="seconds"), len(rows)),
        ).lastrowid
        insert_prices(c, rows, rid)
        if kind == "receipt" and receipt_total is not None:
            c.execute("INSERT INTO receipt_totals(batch,cents) VALUES (?,?)", (rid, receipt_total))
        return rid


def _read_rows(cursor):
    # sqlite3.Row does a linear column lookup for each key in dict(row).
    columns = tuple(col[0] for col in cursor.description)
    return [dict(zip(columns, row)) for row in cursor]


def records(days=None, article=None):
    with db() as c:
        if days:
            # Match distinct product titles before loading months of repeated snapshots.
            args = [(today() - timedelta(days=days - 1)).isoformat()]
            sql = "SELECT * FROM prices WHERE observed>=?"
            if article:
                from prices import matches

                c.create_function("matches", 1, lambda name: matches(article["name"], name))
                sql += """ AND name IN (
                    SELECT name FROM (SELECT name FROM web_products
                                      UNION SELECT name FROM prices WHERE source!='web')
                    WHERE matches(name))"""
            return _read_rows(c.execute(sql + " ORDER BY observed DESC", args))
        # One indexed seek per product, regardless of how many days of snapshots we have.
        # Keep ifnull on both sides so SQLite uses the full expression index, including condition.
        latest = c.execute("""SELECT * FROM prices WHERE id IN (
           SELECT (SELECT p.id FROM prices p WHERE p.source='web'
              AND p.shop=w.shop AND p.name=w.name AND p.quantity=w.quantity AND p.unit=w.unit
              AND p.url=w.url AND ifnull(p.condition,'')=ifnull(w.condition,'')
              ORDER BY p.observed DESC LIMIT 1)
           FROM web_products w
           UNION ALL SELECT id FROM prices WHERE source!='web'
        ) ORDER BY observed DESC,id DESC""")
        return _read_rows(latest)


def overview(offers):
    with db() as c:
        runs = {r["shop"]: dict(r) for r in c.execute("SELECT * FROM runs")}
    day = today()
    counts = Counter(o["shop"] for o in offers if o["source"] == "web" and status(o, day) == "current")
    return [
        dict(
            **runs.get(s, {"shop": s, "success": None, "count": 0, "error": None}),
            available=counts[s],
        )
        for s in SHOPS
    ]

"""Single-household, local SQLite storage shared by the UI, MCP and scheduler."""

import json
import sqlite3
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
        CREATE TABLE IF NOT EXISTS runs (shop TEXT PRIMARY KEY, attempted TEXT, success TEXT, count INTEGER,error TEXT);
        """)
        c.execute("BEGIN IMMEDIATE")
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


def store_web(shop, raw, partial=False):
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
            c.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,NULL)", (shop, stamp, stamp, len(rows)))
    return len(rows)


def failure(shop, message):
    with db() as c:
        c.execute(
            """INSERT INTO runs(shop,attempted,count,error) VALUES(?,?,0,?)
                     ON CONFLICT(shop) DO UPDATE SET attempted=excluded.attempted,error=excluded.error""",
            (shop, now().isoformat(timespec="seconds"), message),
        )


def register(shop, kind, observed, rows):
    with db() as c:
        rid = c.execute(
            "INSERT INTO imports(shop,kind,observed,created,count) VALUES(?,?,?,?,?)",
            (shop, kind, observed, now().isoformat(timespec="seconds"), len(rows)),
        ).lastrowid
        insert_prices(c, rows, rid)
        return rid


def records(days=None, article=None):
    with db() as c:
        if days:
            # Match distinct product titles before loading months of repeated snapshots.
            args = [(today() - timedelta(days=days - 1)).isoformat()]
            sql = "SELECT * FROM prices WHERE observed>=?"
            if article:
                from prices import matches

                c.create_function("matches", 1, lambda name: matches(article["name"], name))
                sql += (
                    " AND name IN (SELECT name FROM (SELECT DISTINCT name FROM prices) WHERE matches(name))"
                )
            return [dict(r) for r in c.execute(sql + " ORDER BY observed DESC", args)]
        # SQLite returns the id from the unique row with MAX(observed) in each
        # group. The snapshots index rules out ties for an individual SKU.
        latest = c.execute("""SELECT * FROM prices WHERE id IN (
           SELECT id FROM (SELECT id,max(observed) FROM prices WHERE source='web'
              GROUP BY shop,name,quantity,unit,url,ifnull(condition,''))
           UNION ALL SELECT id FROM prices WHERE source!='web'
        ) ORDER BY observed DESC,id DESC""")
        return [dict(r) for r in latest]


def overview(offers):
    with db() as c:
        runs = {r["shop"]: dict(r) for r in c.execute("SELECT * FROM runs")}
    return [
        dict(
            **runs.get(s, {"shop": s, "success": None, "count": 0, "error": None}),
            available=sum(
                1
                for o in offers
                if o["shop"] == s and o["source"] == "web" and status(o, today()) == "current"
            ),
        )
        for s in SHOPS
    ]

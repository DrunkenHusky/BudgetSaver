"""Isolated mobile Chromium test. Reads only public web price rows from an existing catalogue.
Run with python qa/galaxy_touch.py --prices data/rappen.db --out ../test-results.
"""

import argparse
import json
import math
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from itertools import combinations
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
BASKET = json.loads((HERE / "family.json").read_text())


def cmd():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE.parent)
    parser.add_argument("--prices", type=Path, help="Use public web data instead of synthetic offers")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=360)
    parser.add_argument("--enter", action="store_true", help="Add all 30 articles through the UI")
    parser.add_argument("--cpu", type=float, default=3)
    parser.add_argument("--latency", type=int, default=60)
    parser.add_argument(
        "--probe", action="store_true", help="Report regressions instead of asserting they have been fixed"
    )
    return parser.parse_args()


def seed(tmp, source, env, a):
    subprocess.run(
        [sys.executable, "-c", "import storage; storage.init()"], cwd=a.root, env=env, check=True
    )
    with sqlite3.connect(tmp / "rappen.db", uri=True) as db:
        if source:
            db.execute("ATTACH DATABASE ? AS base", (source.resolve().as_uri() + "?mode=ro",))
            db.execute("INSERT INTO prices SELECT * FROM base.prices WHERE source='web'")
        else:
            # Fixed offers for CI. All six shops sell each item at a different price.
            date = datetime.now(ZoneInfo("Europe/Zurich")).date().isoformat()
            for index, shop in enumerate(["migros", "coop", "denner", "aldi", "lidl", "ottos"]):
                db.executemany(
                    "INSERT INTO prices(shop,name,quantity,unit,source,observed,url,promo,cents) VALUES (?,?,?,?,'web',?,'https://example.org/',1,?)",
                    [
                        (shop, n, q, u, date, 100 + 10 * ((i + index) % 6))
                        for i, (n, q, u) in enumerate(BASKET)
                    ],
                )
        print("prices", db.execute("SELECT count(*) FROM prices").fetchone()[0], flush=True)
        if not a.enter:
            db.executemany("INSERT INTO items(list,name,quantity,unit) VALUES ('own',?,?,?)", BASKET)
            db.execute("UPDATE settings SET value=json_set(value,'$.active','own') WHERE key='config'")
    if source and source.with_name("images").exists():
        shutil.copytree(source.with_name("images"), tmp / "images")


def summary(values):
    values = sorted(values)
    return dict(
        n=len(values),
        median=round(median(values), 1),
        p95=values[math.ceil(len(values) * 0.95) - 1],
        maximum=values[-1],
    )


def verify(plan):
    # Cross-check the optimizer by enumerating shop combinations from the API's alternatives.
    rows = plan["rows"]
    shops = {s["shop"] for s in plan["singles"]}
    assert len(shops) == 6 and len(rows) == 30
    choices = []
    for count in range(1, plan["limit"] + 1):
        for subset in combinations(shops, count):
            costs = []
            for row in rows:
                available = [o["cents"] * o["packs"] for o in row["alternatives"] if o["shop"] in subset]
                if available:
                    costs.append(min(available))
            choices.append((-len(costs), sum(costs)))
    assert min(choices) == (-plan["count"], plan["total"])
    factors = {"g": 1, "kg": 1000, "l": 1000, "ml": 1, "dl": 100, "cl": 10, "Stk": 1}
    for r in rows:
        o = r["best"]
        if o:
            assert o["status"] == "current" and not o["condition"]
            assert o["total"] == o["cents"] * o["packs"]
            wanted = r["quantity"] * factors[r["unit"]]
            pack = o["quantity"] * factors[o["unit"]]
            assert (o["packs"] - 1) * pack < wanted <= o["packs"] * pack, (r["name"], o)


def run(a, tmp, base):
    w = a.width
    h = round(w * 2340 / 1080)
    counts = {"state": 0, "tick": 0, "images": 0}

    def requests(req):
        if "/api/state" in req.url:
            counts["state"] += 1
        elif "/tick?" in req.url:
            counts["tick"] += 1
        elif "/api/image/" in req.url:
            counts["images"] += 1

    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome"),
            args=["--disable-dev-shm-usage"],
        )
        ctx = b.new_context(
            is_mobile=True,
            has_touch=True,
            device_scale_factor=1080 / w,
            viewport={"width": w, "height": h},
            screen={"width": w, "height": h},
            locale="de-CH",
            timezone_id="Europe/Zurich",
            user_agent="Mozilla/5.0 (Linux; Android 16; SM-S942B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/"
            + b.version
            + " Mobile Safari/537.36",
        )
        ctx.add_init_script(path=HERE / "observe.js")
        p = ctx.new_page()
        p.set_default_timeout(8000)
        errors = []
        misfires = []
        p.on("pageerror", lambda ex: errors.append(str(ex)))
        p.on("request", requests)
        cdp = ctx.new_cdp_session(p)
        cdp.send("Emulation.setCPUThrottlingRate", dict(rate=a.cpu))
        cdp.send("Network.enable")
        cdp.send(
            "Network.emulateNetworkConditions",
            dict(
                offline=False,
                latency=a.latency,
                downloadThroughput=1500000,
                uploadThroughput=500000,
                connectionType="cellular4g",
            ),
        )

        def snap(name):
            p.screenshot(path=a.out / (name + ".png"), scale="css")
            if p.evaluate(
                "document.documentElement.scrollWidth>innerWidth+1 || [...document.querySelectorAll('dialog[open]')].some(x=>x.scrollWidth>x.clientWidth+1)"
            ):
                misfires.append("overflow " + name)

        def tap(key):
            p.locator('[data-do="' + key + '"]').first.tap()

        def swipe():
            for step in range(13):
                cdp.send(
                    "Input.dispatchTouchEvent",
                    dict(
                        type="touchStart" if not step else "touchMove",
                        touchPoints=[
                            dict(x=w * 0.53, y=h * (0.82 - 0.5 * step / 12), radiusX=4, radiusY=4)
                        ],
                    ),
                )
                p.wait_for_timeout(16)
            p.wait_for_timeout(100)
            cdp.send("Input.dispatchTouchEvent", dict(type="touchEnd", touchPoints=[]))
            p.wait_for_timeout(160)

        def insert(selector, txt):
            loc = p.locator(selector)
            loc.tap()
            loc.fill(str(txt))

        def choose(key, unit):
            sel = p.locator(key)
            # Chromium's native picker and keyboard are outside the page in headless mode.
            sel.select_option(unit)

        def pick(id):
            return p.locator('[data-do="tick:' + str(id) + '"]')

        def state():
            return p.request.get(base + "/api/state").json()

        try:
            p.goto(base + "/")
            p.wait_for_selector("#login")
            snap("setup")
            pwd = secrets.token_urlsafe(24)
            insert("[name=setup_code]", (tmp / "setup-code").read_text().strip())
            insert("[name=username]", "FamTest")
            insert("[name=password]", pwd)
            p.locator("[name=remember]").tap()
            p.locator("#login button[type=submit]").tap()
            p.wait_for_selector("#rows")
            assert abs(ctx.cookies()[0]["expires"] - time.time() - 30 * 86400) < 15
            if a.enter:
                tap("lists")
                tap("list:own")
                expect(p.locator("#rows .entry")).to_have_count(0)
                for at, (name, q, unit) in enumerate(BASKET, 1):
                    tap("add")
                    insert("#article [name=name]", name)
                    insert("#article [name=quantity]", q)
                    choose("#article [name=unit]", unit)
                    p.locator("#article button[type=submit]").tap()
                    expect(p.locator("#rows .entry")).to_have_count(at)
                    if p.locator("dialog[open]").count():
                        tap("close")
                    if at % 10 == 0:
                        print("entered", at, flush=True)
            expect(p.locator("#rows .entry")).to_have_count(len(BASKET))
            p.wait_for_timeout(400)
            assert [[r["name"], r["quantity"], r["unit"]] for r in state()["plan"]["rows"]] == BASKET
            entered = p.evaluate("signals.taps") if a.enter else 0
            p.reload()
            p.wait_for_selector("#rows .entry:nth-child(30)")
            ready = p.evaluate("Math.round(performance.now())")
            p.wait_for_timeout(600)
            snap("home")
            checks = []
            for limit in [1, 6, 2]:
                tap("limit:" + str(limit))
                expect(p.locator('[data-do="limit:' + str(limit) + '"]')).to_have_attribute(
                    "aria-pressed", "true"
                )
                plan = state()["plan"]
                assert plan["limit"] == limit
                verify(plan)
                if not a.prices:
                    assert plan["total"] == {1: 3750, 2: 3300, 6: 3000}[limit]
                if not a.probe:
                    assert p.locator(".stop").evaluate_all(
                        "buttons=>buttons.every(b=>b.querySelector('.grow').getBoundingClientRect().right<=b.querySelector('.money').getBoundingClientRect().left+1)"
                    )
                assert plan["total"] == sum(g["total"] for g in plan["groups"]) + plan["fee"]
                assert plan["subtotal"] == sum(r["best"]["total"] for r in plan["rows"] if r["best"])
                assert plan["count"] == sum(g["count"] for g in plan["groups"])
                expect(p.locator(".sum")).to_contain_text(f"{plan['total'] / 100:.2f}")
                checks.append({k: plan[k] for k in ("limit", "count", "total", "groups", "saved")})
            (a.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
            tap("sources")
            expect(p.locator("#modal .logo-row")).to_have_count(6)
            tap("close")
            p.locator("[data-do=singles]:visible").first.tap()
            expect(p.locator("#modal .logo-row")).to_have_count(6)
            snap("comparison")
            p.wait_for_selector("dialog[open]")
            tap("close")
            p.evaluate("scrollTo(0,0)")
            swipe()
            assert p.evaluate("scrollY") > 100
            snap("list")
            tap("filter")
            insert("#searchList", "Tomaten")
            expect(p.locator("#rows .entry")).to_have_count(1)
            p.locator(".entrybody").first.tap()
            p.wait_for_selector("dialog[open] .inset")
            snap("detail")
            p.locator('[data-do^="history:"]').first.tap()
            p.wait_for_selector("#history > *")
            snap("history")
            p.set_viewport_size({"width": h, "height": w})
            snap("landscape")
            p.set_viewport_size({"width": w, "height": h})
            tap("nav:list")
            # Hash navigation is asynchronous. Wait for the restored list and its active filter.
            expect(p.locator("#searchList")).to_be_visible()
            expect(p.locator("#searchList")).to_have_value("Tomaten")
            tap("filter")
            expect(p.locator("#rows .entry")).to_have_count(30)
            tap("sort")
            tap("order:name")
            expect(p.locator("#rows .entry")).to_have_count(30)
            tap("trip")
            p.wait_for_selector(".trip")
            p.wait_for_timeout(700)
            snap("trip")
            ids = p.locator(".trip .tick").evaluate_all("els=>els.map(x=>x.dataset.do.split(':')[1])")
            tick_box = pick(ids[0]).bounding_box()
            for k in counts:
                counts[k] = 0
            for index, pk in enumerate(ids):
                loc = pick(pk)
                box = loc.bounding_box()
                if box["y"] + box["height"] > h - 82:
                    swipe()
                loc.tap()
                expect(pick(pk)).to_have_attribute("aria-checked", "true")
                expect(p.locator(".trip-totals")).to_contain_text(f"{index + 1} von 30")
            p.wait_for_timeout(400)
            snap("finish")
            tick_requests = counts.copy()
            checked = state()["plan"]["rows"]
            assert len(checked) == 30 and all(r["done"] for r in checked)
            # A quick undo/redo must end in the original state, even before the first POST returns.
            t = pick(ids[-1])
            t.tap()
            t.tap()
            p.wait_for_timeout(1000)
            if t.get_attribute("aria-checked") != "true" or not all(
                i["done"] for i in state()["plan"]["rows"]
            ):
                misfires.append("double tap lost")
            report = p.evaluate("signals")
            taps = report["timings"]
            result = dict(
                viewport=[w, h],
                cpu=a.cpu,
                latency=a.latency,
                chrome=b.version,
                plans=checks,
                entry_touches=entered,
                ready_ms=ready,
                trip_requests=tick_requests,
                target=[tick_box["width"], tick_box["height"]],
                tick_ms=summary([x["ms"] for x in taps if x["action"] == "tick"][:30]),
                limit_ms=[x["ms"] for x in taps if x["action"] == "limit"],
                signals={k: report[k] for k in ("taps", "swipes", "pointerTypes")},
                long_tasks=len(report["long"]),
                max_task=max(report["long"], default=0),
            )
            if not a.probe:
                assert min(result["target"]) >= 44
                assert tick_requests["state"] == 0 and tick_requests["tick"] == 30
                assert result["tick_ms"]["n"] == 30 and set(report["pointerTypes"]) == {"touch"}
                # Force a failed write. The UI must show the original value and an error.
                p.route("**/tick?*", lambda route: route.abort(), times=1)
                t.tap()
                expect(p.locator("#snack")).to_contain_text("nicht gespeichert")
                expect(t).to_have_attribute("aria-checked", "true")
                expect(p.locator(".trip-totals")).to_contain_text("30 von 30")
                snap("offline")
            tap("trip")
            tap("nav:sales")
            insert("#query", "Kartoffeln")
            tap("nav:history")
            p.wait_for_timeout(600)
            tap("nav:list")
            p.wait_for_selector("#rows")
            tap("settings")
            tap("logout")
            p.wait_for_selector("#login")
            assert p.request.get(base + "/api/state").status == 401
            insert("[name=username]", "FamTest")
            insert("[name=password]", pwd)
            p.locator("#login button[type=submit]").tap()
            expect(p.locator("#rows .entry")).to_have_count(30)
            if not a.probe:
                expect(p.locator("#rows .entry.done")).to_have_count(30)
            assert ctx.cookies()[0]["expires"] == -1
            result.update(errors=errors, problems=misfires)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            (a.out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            assert a.probe or (not errors and not misfires)
        except Exception:
            print("errors", errors, misfires, flush=True)
            if not p.locator("#login").count():
                snap("failure")
            raise
        finally:
            b.close()


def main():
    a = cmd()
    a.out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ,
            RAPPEN_DATA=str(tmp),
            RAPPEN_AUTO="0",
            RAPPEN_MCP_TOKEN="",
            ORBIT_ACCESS_TOKEN="",
            OLLAMA_MODEL="",
            PYTHON_DOTENV_DISABLED="1",
            RAPPEN_URL=url,
        )
        seed(tmp, a.prices, env, a)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            env=env,
            cwd=a.root,
        )
        try:
            for i in range(100):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            run(a, tmp, url)
        finally:
            proc.terminate()
            proc.wait(timeout=20)


if __name__ == "__main__":
    main()

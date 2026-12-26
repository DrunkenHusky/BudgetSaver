"""Isolated touch test of receipt entry, monthly budgets and reversible shopping rules.

Run with .venv/bin/python qa/coach_touch.py --out /tmp/rappen-coach [--width 412].
"""

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
MILK = "Premium Vollmilch"
CHEAPER = "Prix Garantie Vollmilch"


def serve():
    """Only the list and the public catalogue are seeded. Enter the receipts in the browser."""
    port = int(os.environ["QA_WEB_PORT"])
    if any(Path(os.environ["RAPPEN_DATA"]).iterdir()):
        raise RuntimeError("Coach QA requires an empty, temporary data directory")

    def offline(event, args):
        if event == "socket.connect" or (event == "socket.getaddrinfo" and args[0] != HOST):
            raise PermissionError("No external services in coach QA")

    sys.addaudithook(offline)
    sys.path.insert(0, str(ROOT))
    import uvicorn

    import app
    import storage

    storage.init()
    storage.save("config", dict(storage.DEFAULTS, active="own"))
    with storage.db() as db:
        db.execute("INSERT INTO items(list,name,quantity,unit) VALUES ('own',?,2,'l')", (MILK,))
    storage.store_web(
        "coop",
        [
            {"name": title, "quantity": 1, "unit": "l", "price": price, "url": f"https://example.invalid/{n}"}
            for n, (title, price) in enumerate([(MILK, 3.00), (CHEAPER, 1.50)])
        ],
    )
    uvicorn.run(app.app, host=HOST, port=port, access_log=False, log_level="warning")


def exercise(base, setup, out, width):
    out.mkdir(exist_ok=True, parents=True)
    height = round(width * 2340 / 1080)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome"),
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        ctx = browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=1080 / width,
            is_mobile=True,
            has_touch=True,
            locale="de-CH",
            timezone_id="Europe/Zurich",
            service_workers="block",
        )

        def local_only(route):
            if route.request.url.startswith(base + "/"):
                return route.continue_()
            errors.append("Unexpected external browser request")
            route.abort()

        ctx.route("**/*", local_only)
        page = ctx.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(8000)
        loc = page.locator

        def shot(name):
            page.screenshot(path=out / (name + ".png"), scale="css")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), name
            if loc("#modal").is_visible():
                assert loc("#modal").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), name

        def nav(name):
            target = loc(f'nav [data-do="nav:{name}"]')
            target.tap()
            expect(target).to_have_attribute("aria-current", "page")

        def state():
            return page.evaluate("fetch('/api/state').then(r => r.json())")

        def check_plan(product, total):
            expect(loc("#rows .entrybody")).to_contain_text(f"CHF {total / 100:.2f}")
            plan = state()["plan"]
            (row,) = plan["rows"]
            assert row["name"] == MILK and row["quantity"] == 2 and row["unit"] == "l", row
            best = row["best"]
            assert best["name"] == product and best["packs"] == 2 and best["source"] == "web", best
            assert best["total"] == plan["total"] == total, plan

        def receipt(day, name, quantity, unit, price, count):
            loc('#upload [data-do="manual"]').tap()
            loc("#review [name=shop]").select_option("coop")
            loc("#review [name=observed]").fill(day.isoformat())
            loc("#lines [name=name]").fill(name)
            loc("#lines [name=quantity]").fill(str(quantity))
            loc("#lines [name=unit]").select_option(unit)
            loc("#lines [name=price]").fill(f"{price:.2f}")
            if name == MILK:
                shot("receipt")
            with page.expect_response("**/api/imports") as saved:
                loc("#review [type=submit]").tap()
            assert saved.value.ok and saved.value.request.method == "POST"
            expect(loc("#modal")).not_to_be_visible()
            expect(loc('button[data-do^="import:"]')).to_have_count(count)

        def coach(month, amount):
            expect(loc("#coachRoot")).to_be_visible()
            expect(loc("#coachMonth")).to_have_value(month)
            expect(loc("#coachSpent")).to_contain_text(f"CHF {amount:.2f}")

        def save(selector, method, path):
            with page.expect_response("**/api/coach/" + path) as response:
                loc(selector).tap()
            assert response.value.ok and response.value.request.method == method, response.value.status

        try:
            page.goto(base)
            loc("[name=setup_code]").fill(setup.read_text().strip())
            loc("[name=username]").fill("Testfamilie")
            loc("[name=password]").fill(secrets.token_urlsafe(24))
            loc("#login button").tap()
            check_plan(MILK, 600)
            today = date.fromisoformat(state()["date"])
            # Keep the two statements distinct even when this runs in January.
            january = date(today.year - (today.month == 1), 1, 1)
            month = today.strftime("%Y-%m")
            fruit_month = january.strftime("%Y-%m")
            nav("docs")
            receipt(january, "Erdbeeren", 500, "g", 5.40, 1)
            receipt(today, MILK, 2, "l", 6.00, 2)
            nav("list")
            check_plan(MILK, 600)
            nav("coach")
            coach(month, 6)
            expect(loc("#snack")).to_be_empty(timeout=6000)
            shot("coach")

            loc("#coachMonth").select_option(fruit_month)
            coach(fruit_month, 5.40)
            expect(loc(".coach-tip")).to_contain_text("Erdbeeren")
            expect(loc(".coach-tip .season")).to_contain_text("ausser Saison")
            expect(loc("[data-rule]")).to_have_count(0)
            loc('[data-jump="coachTips"]').tap()
            expect(loc(".coach-tip .season")).to_be_in_viewport()
            shot("january")
            loc("#coachMonth").select_option(month)
            coach(month, 6)
            loc("#coachGoals").tap()
            targets = {"total": 200, "dairy": 5}
            for field, value in targets.items():
                loc(f"#budgetForm [name={field}]").fill(str(value))
            shot("budget")
            save("#budgetForm [type=submit]", "PUT", "goals")
            expect(loc("#modal")).not_to_be_visible()
            page.reload()
            coach(month, 6)
            expect(loc(".coach-progress")).to_contain_text("CHF 194.00")
            expect(loc(".coach-group")).to_contain_text("CHF 5.00")
            expect(loc(".coach-group .warn")).to_be_visible()
            shot("budget-saved")
            loc("#coachGoals").tap()
            for field, value in targets.items():
                assert float(loc(f"#budgetForm [name={field}]").input_value()) == value
            loc('#modal [data-do="close"]').tap()
            expect(loc(".coach-swap")).to_contain_text(CHEAPER)
            expect(loc(".coach-swap strong")).to_contain_text("CHF 3.00")
            loc('[data-jump="coachTips"]').tap()
            expect(loc("[data-rule]")).to_be_in_viewport()
            shot("proposal")
            save("[data-rule]", "POST", "rules")
            expect(loc("[data-clear-rule]")).to_have_count(1)
            coach(month, 6)
            nav("list")
            check_plan(CHEAPER, 300)
            page.reload()
            check_plan(CHEAPER, 300)
            loc("#rows .entrybody").tap()
            expect(loc("#modal")).to_contain_text(CHEAPER)
            expect(loc("#modal")).to_contain_text("Sparregel")
            shot("rule-applied")
            loc('#modal [data-do="close"]').tap()
            nav("coach")
            coach(month, 6)
            loc('[data-jump="coachRules"]').tap()
            expect(loc("[data-clear-rule]")).to_be_in_viewport()
            shot("saved-rule")
            save("[data-clear-rule]", "DELETE", "rules/*")
            expect(loc("[data-clear-rule]")).to_have_count(0)
            nav("list")
            check_plan(MILK, 600)
            page.reload()
            check_plan(MILK, 600)
            shot("restored")
            assert not errors, errors
            result = {
                "viewport": [width, height],
                "monthly_receipts_chf": {month: 6, fruit_month: 5.40},
                "goals_chf": targets,
                "plan_before_with_after_chf": [6, 3, 6],
                "ok": True,
            }
            (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
            print("OK", result, flush=True)
        except Exception:
            print(errors, flush=True)
            if not loc("#login").count():
                page.screenshot(path=out / "failure.png", scale="css")
            raise
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, default=360)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        base = f"http://{HOST}:{port}"
        env = dict(
            os.environ,
            PYTHON_DOTENV_DISABLED="1",
            PYTHONDONTWRITEBYTECODE="1",
            RAPPEN_AUTO="0",
            RAPPEN_URL=base,
            RAPPEN_DATA=tmp,
            RAPPEN_MCP_TOKEN="",
            ORBIT_ACCESS_TOKEN="",
            OLLAMA_MODEL="",
            AI_BASE_URL="",
            AI_API_KEY="",
            QA_WEB_PORT=str(port),
        )
        server = subprocess.Popen([sys.executable, __file__, "--serve"], cwd=ROOT, env=env)
        try:
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError("Test server exited")
                try:
                    with socket.create_connection((HOST, port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Test server timeout")
            exercise(base, Path(tmp) / "setup-code", args.out, args.width)
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    serve() if "--serve" in sys.argv else main()

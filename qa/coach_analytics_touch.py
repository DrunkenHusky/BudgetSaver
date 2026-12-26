"""Isolated monthly coach, single-receipt, savings and category touch checks.

Run with python qa/coach_analytics_touch.py --out /tmp/coach-analytics --width 360.
The ordinary coach test supplies an offline server, private test directory and milk catalogue.
"""

import json
import secrets
import shutil
from datetime import date, timedelta
from unittest.mock import patch

import coach_touch
from playwright.sync_api import expect, sync_playwright

PASTA = "Premium Spaghetti"
DEAL = "Prix Garantie Spaghetti"


def seed(page, today, *, mismatch=True):
    """Create two receipts per month and an unconditional one-day promotion."""
    prior = today.replace(day=1) - timedelta(days=1)
    milk = {"name": coach_touch.MILK, "quantity": 2, "unit": "l", "price": 6}
    pasta = {"name": PASTA, "quantity": 1, "unit": "kg", "price": 4}

    def upload(day, items, shop="coop", kind="receipt", **extra):
        body = {"kind": kind, "observed": day.isoformat(), "shop": shop, "items": items, **extra}
        return page.evaluate("body => api('imports', 'POST', body)", body)["id"]

    upload(prior, [milk])
    upload(prior, [{**milk, "price": 4}], shop="aldi")
    upload(today, [milk], receipt_total=600)
    # A missing CHF 1.00 must stay visible as a discrepancy rather than enter spending.
    batch = upload(today, [milk, pasta], receipt_total=1100 if mismatch else 1000)
    upload(
        today,
        [{"name": DEAL, "quantity": 500, "unit": "g", "price": 1}],
        kind="flyer",
        valid_to=today.isoformat(),
    )
    return batch, prior


def exercise(base, setup, out, width):
    out.mkdir(exist_ok=True, parents=True)
    height = round(width * 2340 / 1080)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome")
        )
        p = browser.new_page(
            viewport={"width": width, "height": height},
            device_scale_factor=1080 / width,
            is_mobile=True,
            has_touch=True,
            locale="de-CH",
            timezone_id="Europe/Zurich",
            service_workers="block",
        )
        p.set_default_timeout(8000)

        def local_only(route):
            if route.request.url.startswith(base + "/"):
                return route.continue_()
            errors.append("Unexpected external browser request")
            return route.abort()

        p.route("**/*", local_only)
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        loc = p.locator

        def shot(name):
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), name
            if loc("#modal").is_visible():
                assert loc("#modal").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), name
            p.screenshot(path=out / f"{name}.png", scale="css")

        def jump(target):
            loc(f'[data-jump="{target}"]').tap()
            expect(loc(f"#{target}")).to_be_in_viewport()

        def group(key):
            return loc(f'.coach-group[data-category="{key}"]')

        def assign(old, new, name):
            group(old).tap()
            dialog = loc("#coachLines")
            expect(dialog.locator("summary")).to_have_count(1)
            expect(dialog.locator("summary")).to_contain_text(coach_touch.MILK)
            dialog.locator("summary").tap()
            combo = dialog.locator("select")
            expect(combo).to_have_value("" if new else old)
            combo.select_option(new)
            shot(name)
            with p.expect_response("**/api/coach/category") as saved:
                dialog.locator("[type=submit]").tap()
            assert saved.value.ok and saved.value.request.method == "PUT"
            assert saved.value.request.post_data_json["category"] == new
            expect(loc("#modal")).not_to_be_visible()

        try:
            p.goto(base)
            loc("[name=setup_code]").fill(setup.read_text().strip())
            loc("[name=username]").fill("Testfamilie")
            loc("[name=password]").fill(secrets.token_urlsafe(22))
            loc("#login button").tap()
            expect(loc("#rows")).to_be_visible()
            day = date.fromisoformat(p.evaluate("D.date"))
            batch, prior = seed(p, day)
            month = day.strftime("%Y-%m")
            previous = prior.strftime("%Y-%m")
            missing = (prior.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
            loc('[data-do="nav:coach"]').tap()
            expect(loc("#coachSpent")).to_have_text("CHF 16.00")
            expect(loc("#coachBatch option")).to_have_count(3)
            expect(loc(".coach-partial")).to_contain_text("1 Bon")
            expect(group("dairy")).to_contain_text("75 %")
            # Milk was bought twice. Only the most recent purchase counts towards savings.
            expect(loc("#coachPotential > .spread strong")).to_have_text("CHF 5.00")
            expect(loc(".coach-rank").first).to_have_attribute("data-tip-category", "dairy")
            expect(loc("#coachBest")).to_contain_text("CHF 3.00")
            loc(".coach-rank").first.scroll_into_view_if_needed()
            shot("ranking")
            loc('[data-tip-category="staples"]').tap()
            expect(loc(".coach-tip")).to_have_count(1)
            expect(loc(".coach-tip")).to_contain_text(DEAL)
            expect(loc(".coach-swap")).to_contain_text("CHF 2.00 weniger")
            shot("filtered")
            loc("#coachBest").tap()
            expect(loc(".coach-tip").first).to_contain_text(coach_touch.CHEAPER)

            loc("#coachBatch").select_option(str(batch))
            expect(loc("#coachSpent")).to_have_text("CHF 10.00")
            expect(loc("#coachGoals")).to_have_count(0)
            expect(loc(".coach-partial")).to_contain_text("CHF 11.00")
            expect(loc(".coach-partial")).to_contain_text("CHF 1.00")
            expect(group("dairy")).to_contain_text("60 %")
            p.evaluate("window.scrollTo(0, 0)")
            shot("receipt")
            jump("coachTrend")
            expect(loc("[data-trend-month]")).to_have_count(6)
            readout = loc(".coach-readout")
            expect(readout).to_contain_text("CHF 16.00")
            expect(readout).to_contain_text("Teilbetrag")
            expect(loc(f'[data-trend-month="{month}"]')).to_contain_text("*")
            loc("#coachTrendCategory").select_option("staples")
            expect(readout).to_contain_text("CHF 4.00")
            loc(f'[data-trend-month="{previous}"]').tap()
            expect(readout).to_contain_text("CHF 0.00")
            loc(f'[data-trend-month="{missing}"]').tap()
            expect(readout).to_contain_text("Kein Bon")
            expect(readout).not_to_contain_text("CHF")
            shot("missing")

            jump("coachAmounts")
            assign("dairy", "drinks", "reassign")
            expect(group("drinks")).to_contain_text("CHF 6.00")
            expect(loc("#coachBatch")).to_have_value(str(batch))
            loc("#coachWholeMonth").tap()
            expect(loc("#coachSpent")).to_have_text("CHF 16.00")
            expect(group("drinks")).to_contain_text("CHF 12.00")
            loc("#coachMonth").select_option(previous)
            expect(loc("#coachSpent")).to_have_text("CHF 10.00")
            # The preference follows the Coop product into the past, but not the ALDI product.
            expect(group("drinks")).to_contain_text("CHF 6.00")
            expect(group("dairy")).to_contain_text("CHF 4.00")
            assign("drinks", "", "automatic")
            expect(group("dairy")).to_contain_text("CHF 10.00")
            expect(group("drinks")).to_have_count(0)
            loc("#coachMonth").select_option(month)
            expect(group("dairy")).to_contain_text("CHF 12.00")
            expect(loc("#coachBatch")).to_have_value("")
            jump("coachTrend")
            loc("#coachTrendCategory").select_option("dairy")
            expect(readout).to_contain_text("CHF 12.00")
            shot("trend")
            assert not errors, errors
            result = {"ok": True, "viewport": [width, height], "receipts": 4, "savings_chf": 5}
            (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
            print("OK", result, flush=True)
        except Exception:
            if not loc("#login").count():
                p.screenshot(path=out / "failure.png", scale="css")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    # Reuse the exact CLI, temporary server and teardown of the regular coach test.
    with patch.object(coach_touch, "exercise", exercise):
        coach_touch.main()

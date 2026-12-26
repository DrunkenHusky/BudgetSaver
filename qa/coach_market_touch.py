"""Offline touch QA for coach market coverage, ranking, trends and review details.

Run with .venv/bin/python qa/coach_market_touch.py --out /tmp/coach-market --width 360.
The analytics and budget checks supply a shared seed and an isolated, network-blocked server.
"""

import json
import os
import secrets
import shutil
import sys
from datetime import date, timedelta
from unittest.mock import patch

import coach_analytics_touch
import coach_touch
from playwright.sync_api import expect, sync_playwright

RICE = "Spitzen Reis"
PICKLES = "Feine Cornichons"
VARIANT = "M-Budget Cornichons"


def serve():
    """Reuse the network-blocked fixture server, replacing only inference and adding one public offer."""
    sys.path.insert(0, str(coach_touch.ROOT))
    import ai_provider
    import storage

    store = storage.store_web

    def catalogue(shop, rows):
        penne = dict(
            name="Demo Penne", unit="g", quantity=500, price=1.25, url="https://example.invalid/penne"
        )
        return store(shop, [*rows, penne])

    def infer(model, system, payload):
        assert model == "offline-demo"
        assert payload == {
            "groups": [{"id": 1, "name": "Spaghetti", "options": [{"id": 1, "name": "Penne"}]}]
        }
        return {"pairs": [[1, 1]], "text": "ignored-provider-output"}

    with (
        patch.dict(
            os.environ,
            AI_PROVIDER="openai",
            AI_MODEL="offline-demo",
            AI_MODELS="",
            AI_AUTH_MODE="bearer",
            AI_BASE_URL="http://127.0.0.1:1/v1",
            AI_EMBED_MODEL="",
        ),
        patch.object(ai_provider, "chat", infer),
        patch.object(storage, "store_web", catalogue),
    ):
        coach_touch.serve()


def seed(page, today):
    batch, prior = coach_analytics_touch.seed(page, today, mismatch=False)

    def upload(day, shop, items, kind="flyer"):
        data = dict(kind=kind, observed=day.isoformat(), shop=shop, items=items)
        if kind == "flyer":
            data["valid_to"] = day.isoformat()
        return page.evaluate("body => api('imports', 'POST', body)", data)["id"]

    def item(name, price, unit="kg", quantity=1):
        return dict(name=name, price=price, unit=unit, quantity=quantity)

    # Although today's rice price beats current offers, the household used to pay less.
    previous = prior.strftime("%Y-%m")
    earlier = upload(prior, "coop", [item(RICE, 1.25)], "receipt")
    upload(prior, "coop", [item(RICE, 1.30)])
    for _ in range(2):
        prior = prior.replace(day=1) - timedelta(days=1)
        upload(prior, "coop", [item(RICE, 1.25)], "receipt")
    upload(today, "coop", [item(RICE, 2), item(PICKLES, 3, "g", 300)], "receipt")
    upload(today, "coop", [item(RICE, 2.30), item(PICKLES, 3, "g", 300)])
    upload(
        today,
        "aldi",
        [
            item("Milsani Vollmilch", 1.20, "l"),
            item("Spaghetti", 1.50),
            item(RICE, 2.20),
            item(PICKLES, 3, "g", 300),
        ],
    )
    upload(
        today,
        "migros",
        [
            item("M-Budget Vollmilch", 1.30, "l"),
            item("Spaghetti", 1.60),
            item(RICE, 2.40),
            item(VARIANT, 1, "g", 300),
        ],
    )
    # This partial subtotal must never outrank a complete basket.
    upload(today, "denner", [item(coach_touch.MILK, 1, "l")])
    return batch, previous, earlier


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

        expected_ai = []

        def local_only(route):
            url = route.request.url
            if url == base + "/api/coach/suggestions" and expected_ai:
                assert route.request.method == "POST" and route.request.post_data_json == expected_ai.pop()
                return route.continue_()
            if url.startswith(base + "/") and "/api/coach/suggestions" not in url:
                return route.continue_()
            errors.append("Unexpected external or AI request")
            return route.abort()

        p.route("**/*", local_only)
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        loc = p.locator

        def shop(key):
            return loc(f"#coachStores [data-market-shop='{key}']")

        def winner(key, total):
            expect(loc("#coachStores .cm-winner")).to_have_attribute("data-market-shop", key)
            expect(loc("#coachStores [data-market-shop]").first).to_have_attribute("data-market-shop", key)
            expect(shop(key)).to_contain_text(total)

        def shot(name):
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), name
            if loc("#modal").is_visible():
                assert loc("#modal").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), name
            p.screenshot(path=out / f"{name}.png", scale="css")

        def close():
            loc('#modal [data-do="close"]').tap()
            expect(loc("#modal")).not_to_be_visible()

        try:
            p.goto(base)
            loc("[name=setup_code]").fill(setup.read_text().strip())
            loc("[name=username]").fill("Testfamilie")
            loc("[name=password]").fill(secrets.token_urlsafe(24))
            loc("#login button").tap()
            expect(loc("#rows")).to_be_visible()
            batch, previous, earlier = seed(p, date.fromisoformat(p.evaluate("D.date")))
            with p.expect_response(lambda r: r.url.split("?")[0] == base + "/api/coach") as report:
                loc('[data-do="nav:coach"]').tap()
            assert report.value.ok, report.value.status
            data = report.value.json()
            market = data["market"]
            assert market["strict"]["winners"] == ["aldi"], market["strict"]
            assert market["flexible"]["winners"] == ["migros"], market["flexible"]
            assert market["good"] == 1 and market["private_count"] >= 3
            assert data["family"]["habits"][0]["name"] == RICE
            expect(loc("#coachSpent")).to_have_text("CHF 21.00")
            expect(loc("#coachMarket")).to_be_visible()
            expect(loc("#coachCoverage")).to_contain_text("5 von 5")
            expect(loc("#coachStores [data-market-shop]")).to_have_count(6)
            winner("aldi", "CHF 11.50")
            expect(shop("denner")).to_contain_text("2 von 5")
            expect(shop("denner")).to_contain_text("Teilbetrag")
            expect(shop("denner")).to_contain_text("CHF 4.00")
            expect(shop("lidl")).to_contain_text("Offen")
            expect(shop("lidl")).not_to_contain_text("CHF 0.00")
            expect(shop("migros")).to_contain_text("4 von 5")
            expect(shop("coop")).to_contain_text("CHF 13.30")
            expect(loc("#marketVariants")).not_to_be_checked()
            shop("aldi").scroll_into_view_if_needed()
            shot("ranking")
            shop("coop").tap()
            expect(loc("#marketShopRows")).to_contain_text(coach_touch.CHEAPER)
            expect(loc("#marketShopRows")).to_contain_text(coach_analytics_touch.DEAL)
            shot("shop")
            close()
            loc("#marketVariants").tap()
            expect(loc("#marketVariants")).to_be_checked()
            winner("migros", "CHF 10.20")
            expect(shop("migros")).to_contain_text("5 von 5")
            shop("migros").tap()
            expect(loc("#marketShopRows")).to_contain_text(VARIANT)
            expect(loc("#marketShopRows")).to_contain_text("Abtropfgewicht")
            shot("variant")
            close()
            loc("#marketVariants").tap()
            expect(loc("#marketVariants")).not_to_be_checked()
            winner("aldi", "CHF 11.50")
            loc('[data-market-saving="dairy"]').tap()
            expect(loc("#marketItems")).to_contain_text(coach_touch.MILK)
            expect(loc("#marketItems")).not_to_contain_text(RICE)
            close()
            for button, text in (("marketPrivate", "Milsani"), ("marketGood", RICE)):
                loc("#" + button).tap()
                expect(loc("#marketItems")).to_contain_text(text)
                shot(button)
                close()
            expect(loc("#coachFamily")).to_contain_text(RICE)
            expect(loc("#coachFamily")).to_contain_text("CHF 1.25")
            loc("#coachFamily").scroll_into_view_if_needed()
            shot("family")
            expect(loc("#coachFunctional")).to_be_visible()
            expect(loc("#coachFunctional")).to_contain_text("Haushalt")
            loc("#coachFunctional").scroll_into_view_if_needed()
            shot("no-ai")
            expect(loc("#coachAI")).to_have_count(0)
            loc('#coachFunctional [data-do="household"]').tap()
            expect(loc("#household")).to_be_visible()
            close()
            loc("#coachBatch").select_option(str(batch))
            expect(loc("#coachCoverage")).to_contain_text("2 von 2")
            expect(loc("#marketHistory")).not_to_be_checked()
            with p.expect_response("**/api/coach/archive?*") as archive:
                loc("#marketHistory").tap()
            assert archive.value.ok and archive.value.json()["positions"] == 2
            expect(loc("#marketHistory")).to_be_checked()
            expect(shop("aldi")).to_contain_text("CHF 3.90")
            shot("historical")
            loc("#marketHistory").tap()
            expect(loc("#marketHistory")).not_to_be_checked()
            loc("#coachWholeMonth").tap()
            expect(loc("#coachCoverage")).to_contain_text("5 von 5")
            # A genuinely different archive: one observed offer on a previous shopping day.
            loc("#coachMonth").select_option(previous)
            expect(loc("#coachSpent")).to_have_text("CHF 11.25")
            loc("#coachBatch").select_option(str(earlier))
            expect(loc("#coachCoverage")).to_contain_text("1 von 1")
            winner("aldi", "CHF 2.20")
            with p.expect_response("**/api/coach/archive?*") as archive:
                loc("#marketHistory").tap()
            assert archive.value.ok and archive.value.json()["positions"] == 1
            expect(shop("coop")).to_contain_text("CHF 1.30")
            expect(shop("aldi")).to_contain_text("Offen")
            expect(loc("#coachStores .cm-winner")).to_have_count(0)
            expect(loc("#marketGood")).to_be_disabled()
            shot("archive")
            loc("#marketHistory").tap()
            winner("aldi", "CHF 2.20")
            # The opt-in and the separate send button must both be explicit touchscreen actions.
            loc("#coachMonth").select_option(data["month"])
            expect(loc("#coachCoverage")).to_contain_text("5 von 5")
            loc("#coachBatch").select_option(str(batch))
            expect(loc("#coachCoverage")).to_contain_text("2 von 2")
            loc('#coachFunctional [data-do="household"]').tap()
            expect(loc("#hhEnabled")).not_to_be_checked()
            loc("#hhEnabled").tap()
            with p.expect_response("**/api/household") as saved:
                loc("#hhSave").tap()
            assert saved.value.ok and saved.value.request.post_data_json["enabled"] is True
            expect(loc("#modal")).not_to_be_visible()
            expect(loc("#coachAI")).to_be_enabled()
            expect(loc("#coachAIResults")).to_be_empty()
            expect(loc("#coachFunctional")).to_contain_text("offline-demo")
            expect(loc("#coachBatch")).to_have_value(str(batch))
            expected_ai.append(dict(confirm=True, month=data["month"], batch=batch, offset=0))
            with p.expect_response("**/api/coach/suggestions") as reply:
                loc("#coachAI").tap()
            assert reply.value.ok and reply.value.json()["checked"] == 1 and not expected_ai
            expect(loc("#coachAIResults")).to_contain_text(coach_analytics_touch.PASTA)
            expect(loc("#coachAIResults")).to_contain_text("Demo Penne")
            expect(loc("#coachAIResults")).to_contain_text("CHF 1.50 weniger")
            expect(loc("#coachAIResults")).to_contain_text("Allergene")
            expect(loc("#coachAIResults")).not_to_contain_text("ignored-provider-output")
            expect(loc("#coachAIResults [data-rule]")).to_have_count(0)
            expect(loc("#coachAI")).not_to_be_visible()
            expect(loc("#snack")).to_be_empty(timeout=6000)
            loc("#coachFunctional").scroll_into_view_if_needed()
            shot("opt-in")
            assert not errors, errors
            result = dict(ok=True, viewport=[width, height], strict="aldi", variants="migros", positions=5)
            (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
            print("OK", result, flush=True)
        except Exception:
            print(errors, flush=True)
            if not loc("#login").count():
                p.screenshot(path=out / "failure.png", scale="css")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        # coach_touch.main launches the selected QA script as an isolated child process.
        with (
            patch.object(coach_touch, "__file__", __file__),
            patch.object(coach_touch, "exercise", exercise),
        ):
            coach_touch.main()

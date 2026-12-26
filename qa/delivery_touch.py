"""Isolated touch comparison on 5013. Default uses synthetic catalogues only."""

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
from pathlib import Path

from galaxy_touch import BASKET, HERE, seed
from playwright.sync_api import expect, sync_playwright

POSTCODE = "5013"


def serve():
    sys.path.insert(0, str(HERE.parent))
    import uvicorn

    import app
    import delivery

    def test_catalog(shop, terms, postcode):
        assert postcode == POSTCODE
        snapshot = os.getenv("DELIVERY_FIXTURE")
        if snapshot:
            return json.loads((Path(snapshot) / (shop + ".json")).read_text())
        data = []
        for n, (name, q, u) in enumerate(BASKET):
            url = (
                f"https://www.migros.ch/de/product/{210000000001 + n}"
                if shop == "migros"
                else f"https://www.coop.ch/de/p/{7100001 + n}"
            )
            data.append(
                dict(
                    name=name,
                    quantity=q,
                    unit=u,
                    price=4,
                    url=url,
                    postcode=postcode if shop == "migros" else None,
                    max_packs=20,
                )
            )
        data.append(dict(data[0], url=data[0]["url"][:-2] + "99", price=6))
        return data

    delivery.catalog.fetch = test_catalog
    uvicorn.run(app.app, host="127.0.0.1", port=int(os.environ["QA_PORT"]), access_log=False)


def exercise(base, setup, out, width):
    out.mkdir(exist_ok=True, parents=True)
    errors = []
    height = round(2340 * width / 1080)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shutil.which("chromium") or shutil.which("google-chrome"))
        ctx = b.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=1080 / width,
            is_mobile=True,
            has_touch=True,
            locale="de-CH",
            timezone_id="Europe/Zurich",
            permissions=["clipboard-read", "clipboard-write"],
        )
        p = ctx.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda e: errors.append(str(e)))

        def shot(name):
            p.screenshot(path=out / (name + ".png"), scale="css")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            if p.locator("dialog[open]").count():
                assert p.evaluate(
                    "document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth+1"
                )

        def touch(key):
            p.locator('[data-do="' + key + '"]:visible').first.tap()

        def fill(name, value):
            f = p.locator('[name="' + name + '"]')
            f.tap()
            f.fill(value)

        def quoted(shop):
            return p.locator(f'[data-shop="{shop}"] .quote-price strong').inner_text()

        try:
            p.goto(base)
            fill("setup_code", setup.read_text().strip())
            fill("username", "Familientest")
            fill("password", secrets.token_urlsafe(22))
            p.locator("#login button").tap()
            p.wait_for_selector("#rows")
            touch("nav:delivery")
            p.wait_for_selector("#deliveryForm")
            shot("form")
            fill("postcode", "501")
            p.locator("#deliveryForm [type=submit]").tap()
            assert not p.locator("#deliveryForm").evaluate("f=>f.checkValidity()")
            fill("postcode", POSTCODE)
            with p.expect_response("**/api/delivery") as event:
                p.locator("#deliveryForm [type=submit]").tap()
            response = event.value
            assert response.status == 200, response.status
            expect(p.locator(".delivery-card")).to_have_count(2, timeout=65000)
            expect(p.locator("[data-shop=migros]")).to_contain_text("Bestand für 5013")
            expect(p.locator("[data-shop=coop]")).to_contain_text("PLZ im Shop prüfen")
            for s in ("coop", "migros"):
                expect(p.locator("[data-shop=" + s + "]")).to_contain_text("30 von 30")
            p.locator(".store-reference").evaluate('el=>el.scrollIntoView({block:"start"})')
            shot("compare")
            p.locator("[data-shop=coop]").evaluate('el=>el.scrollIntoView({block:"start"})')
            shot("coop")
            before = {s: quoted(s) for s in ("coop", "migros")}
            print("Initial", before, flush=True)
            touch("basket:migros")
            expect(p.locator(".delivery-line")).to_have_count(30)
            shot("cart")
            touch("cartcopy:migros")
            expect(p.locator('[data-do="cartcopy:migros"]')).to_have_text("Kopiert")
            assert "Migros" in p.evaluate("navigator.clipboard.readText()")
            p.locator(".transfer summary").tap()
            touch("cartplan:migros")
            expect(p.locator('[data-do="cartplan:migros"]')).to_have_text("Kopiert")
            plan = json.loads(p.evaluate("navigator.clipboard.readText()"))
            assert plan["postcode"] == POSTCODE and len(plan["items"]) == 30
            assert all(i["url"].startswith("https://www.migros.ch/de/product/") for i in plan["items"])
            p.locator(".transfer summary").tap()
            with p.expect_response("**/api/delivery") as event:
                touch("packmore:0")
            assert event.value.ok
            expect(p.locator("#cartLines .delivery-line").first).to_contain_text("zusätzlich")
            assert quoted("migros") != before["migros"] and quoted("coop") == before["coop"]
            touch("packless:0")
            expect(p.locator("[data-shop=migros] .quote-price strong")).to_have_text(before["migros"])
            first = p.locator("#cartLines select").first
            with p.expect_response("**/api/delivery") as change:
                first.select_option("1")
            assert change.value.ok
            expect(p.locator("#cartLines")).not_to_have_attribute("inert", "")
            expect(p.locator("#cartLines select").first).to_have_value("1")
            touch("close")
            touch("basket:coop")
            expect(p.locator("#modal-title")).to_contain_text("Coop")
            touch("close")
            p.locator(".options summary").tap()
            p.locator("[name=pass]").select_option("pass")
            expect(p.locator("[data-shop=migros] .costs")).to_contain_text("LieferungCHF 0.00")
            p.locator("[name=coopSlot]").select_option("500")
            expect(p.locator("[data-shop=coop] .costs")).to_contain_text("ZeitfensterCHF 5.00")
            p.locator(".options").evaluate('el=>el.scrollIntoView({block:"start"})')
            shot("options")
            p.set_viewport_size({"width": height, "height": width})
            shot("landscape")
            p.set_viewport_size({"width": width, "height": height})
            with p.expect_response("**/api/delivery") as save:
                p.locator("[name=auto]").tap()
            assert save.value.ok
            with p.expect_response("**/api/delivery/pause") as pause:
                p.locator("[name=auto]").tap()
            assert pause.value.ok
            assert (
                p.evaluate("() => fetch('/api/delivery').then(r=>r.json()).then(r=>r.settings.auto)")
                is False
            )
            touch("nav:list")
            expect(p.locator("#rows .entry")).to_have_count(30)
            assert not errors, errors
            print("OK", width, flush=True)
        except Exception:
            print(errors, flush=True)
            if not p.locator("#login").count():
                p.screenshot(path=out / "failure.png", scale="css")
            raise
        finally:
            b.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--width", type=int, default=360)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.root = HERE.parent
    args.enter = False
    with tempfile.TemporaryDirectory() as dir_name:
        tmp = Path(dir_name)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ,
            RAPPEN_URL=base,
            RAPPEN_DATA=dir_name,
            RAPPEN_AUTO="0",
            ORBIT_ACCESS_TOKEN="",
            RAPPEN_MCP_TOKEN="",
            OLLAMA_MODEL="",
            PYTHON_DOTENV_DISABLED="1",
            QA_PORT=str(port),
            DELIVERY_FIXTURE=str(args.snapshot.resolve()) if args.snapshot else "",
        )
        seed(tmp, args.prices, env, args)
        server = subprocess.Popen([sys.executable, __file__, "--serve"], env=env)
        try:
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError("Server failed")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.1)
            exercise(base, tmp / "setup-code", args.out, args.width)
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    serve() if "--serve" in sys.argv else main()

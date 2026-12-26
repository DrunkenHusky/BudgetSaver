"""Run with python qa/test_cart_helper.py. All web requests use in-memory fixtures."""

import json
import shutil
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[1] / "static/warenkorb.user.js").read_text()
MIGROS = "https://www.migros.ch/de/product/264280101000"
ONLINE = "https://www.migros.ch/de/product/mo/6754623"
COOP = "https://www.coop.ch/de/p/6495669"
KEY = "rappen.warenkorb.1"
# The initial controls reproduce the public Migros product layout. Success and error responses
# are synthetic and make no assertions about the shop's live post-click markup.
PAGE = """
<!doctype html><html lang="de"><head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="canonical" href="URL_HERE">
<style>button{height:48px}body{min-height:180vh}</style></head><body>
<mo-fulfilment-location-selector>
<span>Lieferung nach</span><span class="fulfilment-location__region">5013 Niedergösgen</span>
</mo-fulfilment-location-selector>
<main class="product-detail-page"><mo-product-detail-core-information>
<mo-product-detail-title><h1 id="product-detail-100017072-title">Banane · Bio</h1></mo-product-detail-title>
<mo-product-detail-price><span class="sale-price">
<span aria-hidden="true" class="actual">3.05</span></span></mo-product-detail-price>
<mo-product-detail-basket-shopping-list id="controls">
<button aria-label="Dem Warenkorb hinzufügen" data-testid="100017072-detail-add-button">
In den Warenkorb</button></mo-product-detail-basket-shopping-list>
</mo-product-detail-core-information></main>
<form><button type="submit">Zur Kasse</button></form>
<script>
window.mode = 'success'
let added=0
document.body.onclick = event => {
  if (!event.target.closest('button')) return
  event.preventDefault()
  sessionStorage.clicks = (Number(sessionStorage.clicks)||0) + 1
  if (!event.target.closest('#controls')) sessionStorage.wrong = 'yes'
  if (window.mode === 'hang') return
  added += window.mode === 'excess' ? 2 : 1
  document.querySelector('#controls').innerHTML =
    '<input type="number" value="'+added+'"><button aria-label="Menge erhöhen">+</button>'
}
</script><script>USER_SCRIPT</script></body></html>
"""


def plan(*urls, packs=1, price=305, name="Banane · Bio"):
    return {
        "app": "Rappen",
        "version": 1,
        "shop": "coop" if urls[0] == COOP else "migros",
        "postcode": "5013",
        "items": [{"url": url, "name": name, "packs": packs, "cents": price} for url in urls],
    }


def exercise(browser, mobile):
    ctx = browser.new_context(
        viewport={"width": 360, "height": 780} if mobile else {"width": 1280, "height": 820},
        is_mobile=mobile,
        has_touch=mobile,
        service_workers="block",
    )
    errors = []
    requests = []

    def fixture(route):
        url = route.request.url
        requests.append(url)
        if url not in (MIGROS, ONLINE, COOP):
            errors.append(url)
            return route.abort()
        body = PAGE.replace("URL_HERE", url).replace("USER_SCRIPT", SCRIPT)
        if url == ONLINE:
            body = body.replace("100017072", "100032383").replace(">3.05<", ">3.–<")
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)

    ctx.route("**/*", fixture)
    page = ctx.new_page()
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(4500)

    def press(label):
        control = page.get_by_role("button", name=label, exact=True)
        control.tap() if mobile else control.click()

    def start(data):
        page.goto(data["items"][0]["url"])
        press("Rappen")
        page.locator("textarea").fill(json.dumps(data))
        press("Plan prüfen")

    def clicks(expected):
        assert int(page.evaluate("sessionStorage.clicks || 0")) == expected
        assert page.evaluate("sessionStorage.wrong") is None

    multi = plan(MIGROS, ONLINE, packs=2)
    multi["items"][1]["cents"] = 300
    start(multi)
    press("2 × hinzufügen")
    page.wait_for_url(ONLINE)
    clicks(2)
    press("2 × hinzufügen")
    page.get_by_text("Alle Mengen im Shop").wait_for()
    clicks(4)
    page.reload()
    page.get_by_text("Alle Mengen im Shop").wait_for()
    clicks(4)
    press("Plan löschen")
    assert page.evaluate("k=>sessionStorage.getItem(k)", KEY) is None

    for bad in (
        plan(MIGROS, MIGROS),
        plan(MIGROS, ONLINE + "?next=untrusted"),
        plan(MIGROS, "https://example.org/de/product/264280101000"),
        plan(MIGROS, "https://www.migros.ch@evil.invalid/de/product/264280101000"),
        plan(MIGROS, "javascript:alert(1)"),
        plan(MIGROS, packs=21),
        plan(MIGROS, packs=1.5),
        plan(MIGROS, price=0),
        {**plan(MIGROS), "shop": "coop"},
    ):
        start(bad)
        page.get_by_text("Ungültiger Plan", exact=False).wait_for()
        clicks(4)

    for mutation in (
        "document.querySelector('.actual').textContent='3.15'",
        "document.querySelector('h1').textContent='Birne'",
        "document.querySelector('h1').id='product-detail-100017065-title'",
        "document.querySelector('.fulfilment-location__region').textContent='9000 St. Gallen'",
        "document.querySelector('#controls button').innerText='Zur Einkaufsliste hinzufügen'",
        "document.querySelector('#controls button').hidden=true",
        "document.querySelector('#controls').append(document.querySelector('#controls button').cloneNode(true))",
        "document.querySelector('#controls button').disabled=true",
        "document.querySelector('form').id='bad';document.querySelector('#controls button').setAttribute('form','bad')",
        "document.querySelector('link').href='https://www.migros.ch/de/product/mo/6754623'",
        "document.querySelector('#controls').innerHTML+='<input type=number value=1>'",
    ):
        start(plan(MIGROS))
        page.evaluate(mutation)
        press("1 × hinzufügen")
        page.get_by_text("Keine Änderung.", exact=False).wait_for()
        clicks(4)
        press("Plan löschen")

    start(plan(MIGROS, packs=3))
    page.evaluate("window.mode='excess'")
    press("3 × hinzufügen")
    page.get_by_text("Gestoppt bei", exact=False).wait_for()
    clicks(5)
    press("Plan löschen")

    start(plan(MIGROS, packs=3))
    page.evaluate("window.mode='hang'")
    press("3 × hinzufügen")
    page.wait_for_function("sessionStorage.clicks === '6'")
    page.reload()
    page.get_by_text("Gestoppt bei", exact=False).wait_for()
    assert not page.get_by_role("button", name="3 × hinzufügen").count()
    clicks(6)
    page.evaluate("k=>sessionStorage[k]=JSON.stringify({...JSON.parse(sessionStorage[k]),expires:1})", KEY)
    page.reload()
    press("Rappen")
    page.locator("textarea").wait_for()
    clicks(6)

    start(plan(MIGROS, packs=3))
    page.evaluate("window.mode='hang'")
    press("3 × hinzufügen")
    page.wait_for_function("sessionStorage.clicks === '7'")
    press("Stopp")
    page.get_by_text("Abgebrochen.", exact=False).wait_for()
    page.wait_for_timeout(350)
    clicks(7)
    assert page.evaluate("k=>sessionStorage.getItem(k)", KEY) is None

    start(plan(COOP, name='<img src=x onerror="alert(1)">'))
    page.get_by_text("Coop bitte manuell", exact=False).wait_for()
    assert page.get_by_role("link").get_attribute("href") == COOP
    assert not page.locator("img").count()
    assert not page.get_by_role("button", name="1 × hinzufügen").count()
    clicks(0)
    assert not errors, errors
    print("Touch" if mobile else "Desktop", "OK", len(requests), "mock pages")
    ctx.close()


def main():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome"),
            args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"],
        )
        try:
            for mobile in (True, False):
                exercise(browser, mobile)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

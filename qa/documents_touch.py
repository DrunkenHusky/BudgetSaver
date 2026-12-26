"""Mobile document workflow against a temporary local household.

Run with Playwright for Python, Chromium, Poppler and Tesseract installed:
    python qa/documents_touch.py
Set QA_DIR to retain CSS-resolution screenshots in a directory of your choosing.
"""

import io
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 3324
URL = f"http://127.0.0.1:{PORT}"
TODAY = datetime.now(ZoneInfo("Europe/Zurich")).date()
SAVED = Path(os.environ["QA_DIR"]) if "QA_DIR" in os.environ else None


@contextmanager
def isolated_server():
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", PORT))
    if SAVED:
        SAVED.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=SAVED) as directory:
        env = dict(
            os.environ,
            RAPPEN_DATA=directory,
            RAPPEN_URL=URL,
            RAPPEN_AUTO="0",
            ORBIT_ACCESS_TOKEN="",
            OLLAMA_MODEL="",
            RAPPEN_MCP_TOKEN="",
            PYTHON_DOTENV_DISABLED="1",
        )
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(PORT),
                "--log-level",
                "warning",
            ],
            cwd=ROOT,
            env=env,
        )
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("QA server did not start")
                try:
                    with urllib.request.urlopen(f"{URL}/healthz", timeout=1) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("QA server unavailable")
            yield Path(directory) / "setup-code"
        finally:
            process.terminate()
            process.wait(timeout=15)


def synthetic_document(kind):
    if kind == "receipt":
        lines = [
            "MIGROS",
            (TODAY - timedelta(days=2)).strftime("%d.%m.%Y"),
            "Butter 250 g      3.50",
            "Eier 6 Stk        4.10",
            "TOTAL             7.60",
        ]
        fmt, ext, mime = "JPEG", "jpg", "image/jpeg"
    else:
        end = TODAY + timedelta(days=5)
        lines = [
            "Denner",
            f"{TODAY:%d.%m.%Y} bis {end:%d.%m.%Y}",
            "Butter 250 g  2.80",
            "Butter 250 g  1.95 mit Supercard",
            "Bananen 1 kg  1.70",
        ]
        fmt, ext, mime = "PDF", "pdf", "application/pdf"
    image = Image.new("RGB", (1320, 580), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 49)
    except OSError:
        font = ImageFont.load_default(size=49)
    draw.multiline_text((60, 44), "\n".join(lines), fill="black", font=font, spacing=38)
    output = io.BytesIO()
    image.save(output, fmt, quality=95)
    return {"name": f"test-{kind}.{ext}", "mimeType": mime, "buffer": output.getvalue()}


class Touch:
    def __init__(self, context, w, h):
        self.page = context.new_page()
        self.page.set_default_timeout(6000)
        self.width = w
        self.height = h
        self.cdp = context.new_cdp_session(self.page)
        self.cdp.send("Network.enable")
        self.latency(60)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def latency(self, ms):
        self.cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": ms,
                "uploadThroughput": 500000,
                "downloadThroughput": 1500000,
                "connectionType": "cellular4g",
            },
        )

    def shot(self, tag):
        if SAVED:
            self.page.screenshot(path=SAVED / f"{self.width}-{tag}.png", scale="css")

    def swipe(self, delta):
        # Real touch input, including when the page behind the dialog is locked.
        y = self.height * (0.78 if delta > 0 else 0.33)
        for step in range(10):
            self.cdp.send(
                "Input.dispatchTouchEvent",
                {
                    "type": "touchStart" if not step else "touchMove",
                    "touchPoints": [{"x": self.width * 0.53, "y": y - step * delta / 9}],
                },
            )
            self.page.wait_for_timeout(24)
        self.page.wait_for_timeout(130)
        self.cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        self.page.wait_for_timeout(200)

    def tap(self, selector):
        loc = self.page.locator(selector)
        expect(loc).to_be_visible()
        for _ in range(10):
            b = loc.bounding_box()
            x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
            target = loc.evaluate("(el,[x,y]) => el.contains(document.elementFromPoint(x,y))", [x, y])
            if target and (selector.startswith("nav ") or y < self.height - 12):
                self.page.touchscreen.tap(x, y)
                self.page.wait_for_timeout(85)
                return
            delta = y - self.height / 2
            self.swipe(max(-0.45 * self.height, min(0.45 * self.height, delta)))
        raise AssertionError(f"Unreachable: {selector} at {b}")

    def fill(self, selector, value):
        self.tap(selector)
        self.page.locator(selector).fill(value)

    def check_layout(self):
        overflow = self.page.evaluate("""() => [document.documentElement, document.querySelector('dialog[open]')]
             .filter(el=>el && el.scrollWidth>el.clientWidth+1)
             .map(el=>[el.tagName,el.scrollWidth,el.clientWidth])""")
        assert not overflow, overflow
        assert not self.errors, self.errors

    def sign_in(self, setup, password):
        p = self.page
        p.goto(URL)
        expect(p.locator("#login")).to_be_visible()
        if setup.exists():
            self.fill("[name=setup_code]", setup.read_text().strip())
        self.fill("[name=username]", "Testfamilie")
        self.fill("[name=password]", password)
        self.tap("#login button[type=submit]")
        expect(p.locator('nav [data-do="nav:docs"]')).to_be_visible()
        self.nav("docs")
        self.check_layout()
        self.shot("docs")

    def nav(self, where):
        self.tap(f'nav [data-do="nav:{where}"]')
        expect(self.page.locator(f'nav [data-do="nav:{where}"]')).to_have_attribute("aria-current", "page")

    def upload(self, data):
        with self.page.expect_file_chooser() as event:
            self.tap("#upload input[type=file]")
        event.value.set_files(data)
        self.tap("#upload [type=submit]")

    def edge_cases(self):
        p = self.page
        self.upload({"name": "corrupt.jpg", "mimeType": "image/jpeg", "buffer": b"invalid"})
        expect(p.locator("#snack")).not_to_be_empty()
        expect(p.locator("#upload [type=submit]")).to_be_enabled()
        self.check_layout()
        # A slow response must not apply the wrong document type after switching tabs.
        self.latency(850)
        with p.expect_response("**/api/extract?kind=receipt") as response:
            self.upload(synthetic_document("receipt"))
            self.tap('[data-do="kind:flyer"]')
        response.value.finished()
        p.wait_for_timeout(200)
        expect(p.locator("#modal[open] #review [name=end]")).to_have_count(0)
        if p.locator("#modal[open]").count():
            self.tap("#modal [data-do=close]")
        self.latency(60)

    def inspect(self, kind):
        p = self.page
        self.tap(f'[data-do="kind:{kind}"]')
        self.upload(synthetic_document(kind))
        expect(p.locator("#review")).to_be_visible(timeout=20000)
        self.shot(f"{kind}-review")
        self.check_layout()
        print(self.width, kind, p.locator("#review small").first.text_content(), flush=True)
        assert "OCR" in p.locator("#review small").first.text_content()
        expect(p.locator("#review [name=shop]")).to_have_value("migros" if kind == "receipt" else "denner")
        expect(p.locator("#lines section")).to_have_count(2 if kind == "receipt" else 3)
        if kind == "receipt":
            expect(p.locator("#review [name=observed]")).to_have_value(
                (TODAY - timedelta(days=2)).isoformat()
            )
            self.fill("#lines section:nth-child(1) [name=price]", "3.25")
            self.tap("#lines section:nth-child(2) [data-do=drop]")
            self.tap("#review [data-do=line]")
            self.fill("#lines section:nth-child(2) [name=name]", "Hausbrot")
            self.fill("#lines section:nth-child(2) [name=price]", "4.30")
            expect(p.locator("#receiptDifference")).to_contain_text("CHF 0.05 weniger")
            assert not p.locator("#review").evaluate("form => form.checkValidity()")
            self.shot("difference")
            self.tap("#receiptAck")
            assert p.locator("#review").evaluate("form => form.checkValidity()")
        else:
            expect(p.locator("#review [name=start]")).to_have_value(TODAY.isoformat())
            expect(p.locator("#review [name=end]")).to_have_value((TODAY + timedelta(days=5)).isoformat())
            expect(p.locator("#lines section:nth-child(2) [name=condition]")).to_have_value("mit Supercard")
            assert float(p.locator("#lines section:nth-child(3) [name=price]").input_value()) == 1.70
            self.fill("#lines section:nth-child(2) [name=condition]", "nur mit Treuekarte")
        self.check_layout()
        self.shot(f"{kind}-edited")
        self.latency(600)
        self.tap("#review [type=submit]")
        if p.locator("#review [type=submit]").is_visible():
            self.tap("#review [type=submit]")
        expect(p.locator("#modal")).not_to_be_visible()
        self.latency(60)
        expect(p.locator('button[data-do^="import:"]')).to_have_count(1 if kind == "receipt" else 2)
        p.reload()
        expect(p.locator('button[data-do^="import:"]')).to_have_count(1 if kind == "receipt" else 2)

    def history(self, expected):
        self.nav("history")
        self.fill("#lookup [name=name]", "Butter")
        self.fill("#lookup [name=quantity]", "0.25")
        expect(self.page.locator("#lookup [name=unit]")).to_have_value("kg")
        self.tap("#lookup [type=submit]")
        expect(self.page.locator("#history")).to_contain_text(expected)
        self.check_layout()
        self.shot("history-" + expected.split()[-1])

    def remove(self, kind):
        self.nav("docs")
        target = self.page.locator('button[data-do^="import:"]').filter(has_text=kind)
        expect(target).to_have_count(1)
        ident = target.get_attribute("data-do")
        self.tap(f'[data-do="{ident}"]')
        expect(self.page.locator("#modal")).to_contain_text(
            "nur mit Treuekarte" if kind == "Prospekt" else "Hausbrot"
        )
        self.check_layout()
        self.tap('[data-do^="delimport:"]')
        self.tap("#yes")
        expect(target).to_have_count(0)

    def check_prices(self, expected):
        result = self.page.request.get(URL + "/api/compare?name=Butter&quantity=250&unit=g").json()
        assert [(o["status"], o["total"]) for o in result["offers"]] == expected, result

    def shopping_list(self):
        self.nav("docs")
        self.tap('[data-do="kind:list"]')
        p = self.page
        before = p.request.get(URL + "/api/state").json()["counts"].get("own", 0)
        self.upload(dict(name="liste.txt", mimeType="text/plain", buffer=b"2 x 125 g Butter\n6 Eier"))
        expect(p.locator("#lines section")).to_have_count(2)
        expect(p.locator("#review [name=price]")).to_have_count(0)
        expect(p.locator("#lines section:first-child [name=quantity]")).to_have_value("250")
        self.check_layout()
        self.shot("list")
        self.tap("#review [type=submit]")
        expect(p.locator('nav [data-do="nav:list"]')).to_have_attribute("aria-current", "page")
        rows = p.request.get(URL + "/api/state").json()
        assert rows["prefs"]["active"] == "own" and rows["counts"]["own"] == before + 2
        assert not rows["imports"] and not p.request.get(URL + "/api/coach").json()["receipts"]
        self.check_layout()

    def run(self, setup, password):
        self.sign_in(setup, password)
        self.edge_cases()
        self.inspect("receipt")
        self.check_prices([])
        self.history("Tiefstpreis CHF 3.25 bei Migros")
        self.nav("docs")
        self.inspect("flyer")
        self.check_prices([("current", 280), ("conditional", 195)])
        self.history("Tiefstpreis CHF 2.80 bei Denner")
        expect(self.page.locator("#history")).not_to_contain_text("CHF 1.95")
        expect(self.page.locator("#history .chart")).to_be_visible()
        self.remove("Prospekt")
        self.check_prices([])
        self.history("Tiefstpreis CHF 3.25 bei Migros")
        self.remove("Kassenbon")
        self.history("Noch keine Preisdaten")
        self.shopping_list()


def main():
    password = secrets.token_urlsafe(24)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome"), headless=True
        )
        for w, h in ((360, 780), (412, 892)):
            context = browser.new_context(
                viewport={"width": w, "height": h},
                device_scale_factor=3,
                is_mobile=True,
                has_touch=True,
                locale="de-CH",
                user_agent=f"Mozilla/5.0 (Linux; Android 16; SM-S942B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{browser.version} Mobile Safari/537.36",
                timezone_id="Europe/Zurich",
            )
            client = Touch(context, w, h)
            try:
                with isolated_server() as setup:
                    client.run(setup, password)
                print(f"{w}×{h} DPR 3: OK", flush=True)
            except Exception:
                if not client.page.locator("#login").count():
                    client.shot("failure")
                raise
            finally:
                context.close()
        browser.close()


if __name__ == "__main__":
    main()

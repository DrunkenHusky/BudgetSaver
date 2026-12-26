"""Exercise the real household UI, local catalogue and API with an isolated HTTP AI fixture.

Run from the project root with .venv/bin/python qa/smart_touch.py --out /tmp/rappen-smart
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
import threading
import time
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
QUERY = "Gschwellti"
BASIC = "Kartoffeln festkochend"
BIO = "Bio Kartoffeln Erdhof"
OTHER = "Kartoffelchips mit Paprika"
CATALOGUE = {BASIC: ("coop", 2.00), BIO: ("migros", 2.30), OTHER: ("aldi", 1.00)}


class Provider(BaseHTTPRequestHandler):
    """Speak the OpenAI JSON protocol, checking exactly which data leaves the application."""

    def log_message(self, *_):
        pass

    def reply(self, body):
        model = body["model"]
        if self.path == "/v1/embeddings":
            assert model == "test-v" and set(body) == {"input", "model"}
            assert set(body["input"]) == {QUERY, *CATALOGUE}
            self.server.calls.append(("embeddings", model))
            return {
                "data": [
                    {"index": i, "embedding": [0, 1] if name == OTHER else [1, 0]}
                    for i, name in reversed(list(enumerate(body["input"])))
                ]
            }
        assert self.path == "/v1/chat/completions" and model in {"test-a", "test-b"}
        assert set(body) == {"model", "messages"}
        system, user = body["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        payload = json.loads(user["content"])
        if "queries" in payload:
            assert payload == {"queries": [QUERY]}
            result = {"terms": ["Kartoffeln"]}
            self.server.calls.append(("alias", model))
        else:
            (item,) = payload["items"]
            names = item["products"]
            assert set(names) == set(CATALOGUE)
            assert payload == {"items": [{"id": 0, "query": QUERY, "products": names}]}
            result = {
                "items": [
                    {
                        "id": 0,
                        "same": [names.index(BASIC), names.index(BIO)],
                        "alternative": [],
                        "reject": [names.index(OTHER)],
                    }
                ]
            }
            self.server.calls.append(("classify", model))
        return {"choices": [{"message": {"role": "assistant", "content": json.dumps(result)}}]}

    def do_POST(self):
        try:
            assert "Authorization" not in self.headers
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert "Privatbon" not in str(body) and "Profilmarke" not in str(body)
            data = json.dumps(self.reply(body)).encode()
        except (AssertionError, ValueError, KeyError, TypeError) as exc:
            self.server.errors.append(f"Unexpected request to {self.path}: {exc!r}")
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve():
    """The child process can connect only to the fixture. No Orbit, shops or real provider."""
    data = Path(os.environ["RAPPEN_DATA"])
    if any(data.iterdir()):
        raise RuntimeError("The smart QA requires an empty, temporary data directory")
    ai_port = int(os.environ["QA_AI_PORT"])
    web_port = int(os.environ["QA_WEB_PORT"])

    def local_only(event, args):
        if event == "socket.getaddrinfo" and args[0] != HOST:
            raise PermissionError("Unexpected DNS lookup in smart QA")
        if event == "socket.connect" and args[1] != (HOST, ai_port):
            raise PermissionError("Unexpected outbound connection in smart QA")

    sys.addaudithook(local_only)
    sys.path.insert(0, str(ROOT))
    import uvicorn

    import app
    import prices
    import storage

    storage.init()
    storage.save("config", dict(storage.DEFAULTS, active="own"))
    with storage.db() as db:
        db.execute("INSERT INTO items(list,name,quantity,unit) VALUES ('own',?,1,'kg')", (QUERY,))
    for name, (shop, price) in CATALOGUE.items():
        item = {
            "name": name,
            "quantity": 1,
            "unit": "kg",
            "price": price,
            "url": f"https://example.invalid/{shop}",
        }
        storage.store_web(shop, [item])
    receipt = prices.offer({"name": "Privatbon", "price": 5, "unit": "kg"}, "aldi", source="receipt")
    storage.register("aldi", "receipt", receipt["observed"], [receipt])
    uvicorn.run(app.app, host=HOST, port=web_port, access_log=False, log_level="warning")


def exercise(base, setup, provider, out, width):
    out.mkdir(parents=True, exist_ok=True)
    errors = provider.errors
    height = round(width * 2340 / 1080)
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

        def route(request):
            if request.request.url.startswith(base + "/"):
                return request.continue_()
            errors.append("Unexpected external browser request")
            request.abort()

        ctx.route("**/*", route)
        p = ctx.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        entry = p.locator("#rows .entrybody")
        dialog = p.locator("#modal")

        def shot(name):
            p.screenshot(path=out / (name + ".png"), scale="css")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            if dialog.is_visible():
                assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")

        def touch(key):
            p.locator(f'[data-do="{key}"]:visible').first.tap()

        def get(path):
            return p.evaluate("path => fetch('/api/' + path).then(r => r.json())", path)

        def row():
            (item,) = get("state")["plan"]["rows"]
            return item

        def profile():
            touch("settings")
            p.locator('#prefs [data-do="household"]').tap()
            expect(p.locator("#household")).to_be_visible()

        def save(resolve=False):
            with (
                p.expect_response("**/api/resolve") if resolve else nullcontext() as result,
                p.expect_response("**/api/household") as update,
            ):
                p.locator("#hhSave").tap()
            assert update.value.ok and update.value.request.method == "PUT"
            expect(dialog).not_to_be_visible()
            if resolve:
                assert result.value.ok and result.value.json() == {
                    "status": "ready",
                    "count": 1,
                    "embedded": True,
                }

        def best(name):
            expect(entry).to_contain_text(f"CHF {CATALOGUE[name][1]:.2f}")
            item = row()
            assert item["best"]["name"] == name, item
            assert OTHER not in {alt["name"] for alt in item["alternatives"]}
            return item

        try:
            p.goto(base)
            p.locator("[name=setup_code]").fill(setup.read_text().strip())
            p.locator("[name=username]").fill("Familientest")
            p.locator("[name=password]").fill(secrets.token_urlsafe(24))
            p.locator("#login button").tap()
            expect(entry).to_contain_text(QUERY)
            assert row()["best"] is None
            shot("before")
            profile()
            expect(p.locator("#hhEnabled")).not_to_be_checked()
            expect(p.locator("#hhPremium")).to_have_value("25")
            p.locator("#hhEnabled").tap()
            p.locator("#hhModel").select_option("test-a")
            shot("provider")
            p.locator("#hhLearn").tap()
            p.locator("#hhBrands").fill("Profilmarke")
            shot("profile")
            assert not provider.calls
            save(resolve=True)
            item = best(BASIC)
            assert item["best"]["match"] == "KI-Zuordnung"
            bio_id = next(o["id"] for o in item["alternatives"] if o["name"] == BIO)
            shot("resolved")
            entry.tap()
            expect(dialog).to_contain_text(BIO)
            shot("detail")
            with p.expect_response("**/api/resolve") as repeated:
                touch(f"smartQuery:{item['id']}")
            assert repeated.value.json()["status"] == "cached"
            expect(p.locator(f'[data-do="smartQuery:{item["id"]}"]')).to_be_enabled()
            with p.expect_response("**/api/household/remember") as remembered:
                touch(f"remember:{bio_id}")
            assert remembered.value.ok
            expect(dialog).to_contain_text("Gemerkt")
            assert best(BIO)["best"]["match"] == "Gemerkt"
            if dialog.is_visible():
                touch("close")
            profile()
            p.locator("#hhMemory > summary").tap()
            expect(p.locator("#hhMemory")).to_contain_text(BIO)
            p.locator("#hhMemory").evaluate("el => el.scrollIntoView({block:'center'})")
            shot("remembered")
            p.locator("[data-forget]").tap()
            with p.expect_response("**/api/household/forget") as forgotten:
                p.locator("#hhConfirm").tap()
            assert forgotten.value.ok
            expect(p.locator("[data-forget]")).to_have_count(0)
            assert not get("household")["memory"]
            best(BASIC)
            p.locator("#hhOrganic").tap()
            p.locator("#hhModel").select_option("test-b")
            save(resolve=True)
            assert best(BIO)["best"]["premium"] == 30
            assert get("state")["smart"]["model"] == "test-b"
            profile()
            p.locator("#hhPremium").fill("0")
            shot("zero-premium")
            save()
            best(BASIC)
            profile()
            expect(p.locator("#hhPremium")).to_have_value("0")
            p.locator("#hhAvoid").fill("festkochend")
            shot("filter")
            save()
            assert len(best(BIO)["alternatives"]) == 1
            entry.tap()
            expect(dialog).to_contain_text(BIO)
            expect(dialog).not_to_contain_text(BASIC)
            shot("exclusion")
            touch("close")
            profile()
            p.locator("#hhEnabled").tap()
            save()
            assert row()["best"] is None
            assert not get("state")["smart"]["enabled"]
            assert not errors, errors
            assert provider.calls == [
                ("alias", "test-a"),
                ("embeddings", "test-v"),
                ("classify", "test-a"),
                ("alias", "test-b"),
                ("classify", "test-b"),
            ], provider.calls
            result = {"viewport": [width, height], "query": QUERY, "calls": provider.calls, "ok": True}
            (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
            print("OK", result, flush=True)
        except Exception:
            print(errors, provider.calls, flush=True)
            if not p.locator("#login").count():
                p.screenshot(path=out / "failure.png", scale="css")
            raise
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--width", type=int, default=360)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer((HOST, 0), Provider) as provider:
        provider.calls, provider.errors = [], []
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
            QA_WEB_PORT=str(port),
            QA_AI_PORT=str(provider.server_port),
            AI_BASE_URL=f"http://{HOST}:{provider.server_port}/v1",
            AI_API_KEY="",
            AI_MODEL="test-a",
            AI_MODELS="test-b",
            AI_EMBED_MODEL="test-v",
        )
        threading.Thread(target=provider.serve_forever, daemon=True).start()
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
            exercise(base, Path(tmp) / "setup-code", provider, args.out, args.width)
        finally:
            provider.shutdown()
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    serve() if "--serve" in sys.argv else main()

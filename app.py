"""Rappen, an owner-only Swiss grocery comparison app."""

import asyncio
import hashlib
import io
import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from PIL import Image

import ai_provider
import auth
import coach
import crawler
import delivery
import documents
import household
import matching
import orbit
import prices
import receipt_catalogue
import semantic
import storage
from api_models import (
    Article,
    ForgetSelection,
    Import,
    Login,
    ModelCheck,
    Resolve,
    Selection,
    Settings,
    ShoppingList,
)
from config import DATA, INTERVAL, ORIGIN, ROOT, SHOPS, today
from mcp_server import server

key = os.getenv("RAPPEN_MCP_TOKEN", "")
origin_host = urlsplit(ORIGIN).netloc
mcp_app = server.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=list({origin_host, "127.0.0.1:*", "localhost:*", "[::1]:*"}),
        allowed_origins=list({ORIGIN, "http://127.0.0.1:*", "http://localhost:*"}),
    ),
)


async def worker():
    cycle = 0
    while True:
        if cycle % 15 == 0 and orbit.state()["connected"]:
            try:
                rows = await orbit.sync()
                if rows and not crawler.due():
                    await run_in_threadpool(crawler.lookup, [r["name"] for r in rows])
            except Exception:
                pass  # orbit_status contains the error for the UI
        if cycle % 5 == 0:
            await run_in_threadpool(crawler.refresh)
        if cycle % 15 == 0:
            await run_in_threadpool(delivery.scheduled)
        cycle += 1
        await asyncio.sleep(60)


@asynccontextmanager
async def life(app):
    storage.init()
    auth.init()
    task = None
    async with server.session_manager.run():
        if os.getenv("RAPPEN_AUTO", "1") != "0":
            task = asyncio.create_task(worker())
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1200, compresslevel=3)
app.mount("/static", StaticFiles(directory=ROOT / "static"))
ocr_gate = asyncio.Semaphore(1)
image_gate = asyncio.Semaphore(5)


@app.middleware("http")
async def protect(request: Request, call_next):
    path = request.url.path
    if path.startswith("/mcp"):
        if not key:
            return Response(status_code=404)
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), ("Bearer " + key).encode()
        ):
            return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
    elif path.startswith("/api/"):
        if request.headers.get("sec-fetch-site") == "cross-site" and path != "/api/orbit/callback":
            return Response(status_code=403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-rappen") != "1":
            return Response(status_code=403)
        if path not in {"/api/session", "/api/login", "/api/logout"}:
            request.state.username = await run_in_threadpool(auth.current, request)
            if not request.state.username:
                return JSONResponse({"detail": "Bitte anmelden."}, 401, headers={"Cache-Control": "no-store"})
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") not in (None, ORIGIN):
            return Response(status_code=403)
        content_length = request.headers.get("content-length") or "0"
        if not content_length.isdecimal() or int(content_length) > documents.MAX_BYTES + 65536:
            return JSONResponse({"detail": "Datei zu gross (max. 20 MiB)."}, 413)
    response = await call_next(request)
    if ORIGIN.startswith("https://"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'; form-action 'self'"
    )
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/healthz")
def health():
    with storage.db() as c:
        c.execute("SELECT 1 FROM settings LIMIT 1")
    return dict(status="ok")


@app.get("/api/session")
def session(request: Request):
    return dict(username=auth.current(request), setup=auth.needs_setup())


@app.post("/api/login")
def login(data: Login, request: Request, response: Response):
    if data.setup_code is not None:
        name = auth.setup(
            response, data.username, data.password, data.setup_code, data.remember, request=request
        )
    else:
        name = auth.login(response, data.username, data.password, data.remember, request=request)
    return dict(username=name)


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.logout(request, response)
    return dict(ok=True)


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/state")
def index_data():
    prefs = storage.settings()
    rows = storage.items(prefs["active"])
    offers = storage.records()
    matcher = matching.Matcher([r["name"] for r in rows])
    profile = matcher.context.profile
    cfg, model, active = semantic.settings(profile)
    shopping = prices.plan(rows, offers, prefs["limit"], prefs["fee"], prefs["enabled"], matcher=matcher)
    with storage.db() as c:
        counts = {row[0]: row[1] for row in c.execute("SELECT list,count(*) FROM items GROUP BY list")}
        imports = [dict(r) for r in c.execute("SELECT * FROM imports ORDER BY id DESC")]
    return dict(
        prefs=prefs,
        counts=counts,
        shops=SHOPS,
        date=today(),
        orbit=orbit.state(),
        plan=shopping,
        ai=documents.ai_configured(),
        smart=dict(
            enabled=active,
            requested=profile.enabled,
            model=model,
            configured=cfg["configured"],
            classified=len(matcher.rules),
            max_premium=profile.max_premium,
        ),
        mcp=bool(key),
        interval=INTERVAL,
        sources=storage.overview(offers),
        running=list(crawler.running),
        imports=imports,
    )


@app.put("/api/settings")
def settings(prefs: Settings):
    storage.save("config", prefs.model_dump())
    return {"ok": True}


@app.post("/api/reset-sample")
def reset():
    with storage.db() as c:
        storage.seed(c)
    return {"ok": True}


@app.post("/api/items")
def add_item(article: Article):
    group = storage.settings()["active"]
    if group == "orbit":
        raise HTTPException(409, "Bitte in Orbit hinzufügen.")
    with storage.db() as c:
        pk = c.execute(
            "INSERT INTO items(list,name,quantity,unit) VALUES (?,?,?,?)",
            (group, article.name, article.quantity, article.unit),
        ).lastrowid
    return {"id": pk}


@app.post("/api/items/import")
def append_list(body: ShoppingList):
    """Append only approved rows to the local list, never write prices or modify Orbit."""
    with storage.db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.executemany(
            "INSERT INTO items(list,name,quantity,unit) VALUES ('own',?,?,?)",
            [(item.name, item.quantity, item.unit) for item in body.items],
        )
        c.execute("""UPDATE settings SET value=json_set(value,'$.active','own') WHERE key='config'""")
    return {"added": len(body.items)}


@app.post("/api/items/{pk}/tick")
def tick(pk: int, done: bool):
    with storage.db() as c:
        if not c.execute("UPDATE items SET done=? WHERE id=?", (done, pk)).rowcount:
            raise HTTPException(404, "Der Artikel fehlt.")
    return {"ok": True}


@app.put("/api/items/{pk}")
def change_item(pk: int, article: Article):
    with storage.db() as c:
        if not c.execute(
            "UPDATE items SET name=?,quantity=?,unit=? WHERE id=? AND list!='orbit'",
            (article.name, article.quantity, article.unit, pk),
        ).rowcount:
            raise HTTPException(409, "Artikel fehlt oder ist in Orbit.")
    return {"ok": True}


@app.delete("/api/items/{pk}")
def remove_item(pk: int):
    with storage.db() as c:
        if not c.execute("DELETE FROM items WHERE id=? AND list!='orbit'", (pk,)).rowcount:
            raise HTTPException(409, "Artikel fehlt oder ist in Orbit.")
    return {"ok": True}


@app.get("/api/coach")
def analyse(month: str | None = None, batch: int | None = Query(None, gt=0)):
    try:
        return coach.report(month, batch)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None


@app.get("/api/coach/archive")
def archive_prices(month: str, batch: int = Query(..., gt=0)):
    try:
        return coach.market_report(month, batch, historical=True)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None


@app.post("/api/coach/suggestions")
def ai_alternatives(body: coach.AIRequest):
    try:
        return coach.suggestions(body)
    except (ValueError, ai_provider.ProviderError) as err:
        raise HTTPException(400, str(err)) from None


@app.get("/api/coach/lines")
def category_lines(month: str, category: str, batch: int | None = Query(None, gt=0)):
    try:
        return {"items": coach.lines(month, category, batch)}
    except ValueError as err:
        raise HTTPException(400, str(err)) from None


@app.put("/api/coach/category")
def set_category(data: coach.CategoryChange):
    try:
        coach.change_category(data)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    return {"ok": True}


@app.put("/api/coach/goals")
def set_goals(data: coach.Goals):
    storage.save("coach_goals", data.model_dump())
    return {"ok": True}


@app.post("/api/coach/rules")
def save_rule(data: coach.Rule):
    try:
        coach.accept(data)
    except ValueError as err:
        raise HTTPException(409, str(err)) from None
    return {"ok": True}


@app.delete("/api/coach/rules/{rule_id}")
def remove_rule(rule_id: int):
    coach.savings.forget(rule_id)
    return {"ok": True}


@app.get("/api/household")
def household_settings():
    provider = ai_provider.config()
    provider.pop("namespace", None)
    profile, changed = household.load_with_consent()
    provider["needs_consent"] = changed
    return dict(profile=profile.model_dump(), provider=provider, memory=household.memory())


@app.put("/api/household")
def update_household(profile: household.Profile):
    config, _, enabled = semantic.settings(profile)
    if profile.enabled and not enabled:
        raise HTTPException(400, "Bitte den KI-Anbieter und das Modell konfigurieren.")
    if profile.model and profile.model not in config["models"]:
        if profile.enabled:
            raise HTTPException(400, "Das Modell ist nicht verfügbar.")
        profile.model = ""
    household.save(profile)
    return {"ok": True}


@app.post("/api/household/remember")
def remember(body: Selection):
    with storage.db() as c:
        row = c.execute("SELECT * FROM prices WHERE id=?", (body.product_id,)).fetchone()
    if not row or prices.status(dict(row), today()) != "current" or household.Context().blocked(row["name"]):
        raise HTTPException(400, "Dieses Produkt ist aktuell nicht auswählbar.")
    try:
        household.remember(body.query, row["name"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    return {"ok": True}


@app.post("/api/household/forget")
def forget_selection(body: ForgetSelection):
    try:
        household.forget(body.query)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    return {"ok": True}


@app.post("/api/resolve")
def resolve(body: Resolve):
    terms = [body.query] if body.query else [r["name"] for r in storage.items() if not r["done"]]
    return semantic.resolve(terms, storage.records())


@app.post("/api/household/test-model")
def check_model(body: ModelCheck):
    try:
        return {"model": semantic.check_model(body.model)}
    except ai_provider.ProviderError as err:
        raise HTTPException(400, str(err)) from None


@app.get("/api/delivery")
def delivery_config():
    return delivery.preferences()


@app.post("/api/delivery/pause")
def pause_delivery():
    settings = storage.settings("delivery", {})
    storage.save("delivery", dict(settings, auto=False))
    return {"auto": False}


@app.post("/api/delivery")
def delivery_compare(options: delivery.Request):
    try:
        return delivery.compare_current(options)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@app.get("/api/search")
def search(
    q: str = Query("", max_length=120),
    shop: str = "",
    promo: bool = False,
    skip: int = Query(0, ge=0),
    take: int = Query(25, ge=1, le=80),
):
    day = today()
    matcher = matching.Matcher([q])
    opts = []
    for o in storage.records():
        if shop and o["shop"] != shop or promo and not o["promo"]:
            continue
        tag = prices.status(o, day)
        if tag not in ("current", "conditional"):
            continue
        meta = matcher.search(q, o)
        if meta is not None:
            opts.append(dict(o, status=tag, **meta))
    opts.sort(
        key=lambda o: (
            o["status"] != "current",
            o.get("confidence") == "prüfen",
            -o.get("preference", 0),
            -(1 - o["cents"] / o["regular"] if o["regular"] else 0),
            not o["promo"],
            len(o["name"]),
            o["name"],
        )
    )
    return dict(total=len(opts), results=opts[skip : skip + take])


@app.get("/api/compare")
def compare(
    name: str = Query(min_length=1, max_length=210),
    quantity: float = Query(1, gt=0, le=100000),
    unit: str = "Stk",
    days: int = Query(90, ge=1, le=365),
):
    item = dict(name=name, quantity=quantity, unit=unit)
    matcher = matching.Matcher([name])
    opts = prices.comparison(item, storage.records(), matcher=matcher, suggestions=True)
    suggestions = [o for o in opts if o["confidence"] == "prüfen" and o["status"] == "current"][:6]
    opts = [o for o in opts if o["confidence"] != "prüfen"]
    ranking = []
    for shop in SHOPS:
        matches = [o for o in opts if o["shop"] == shop and o["status"] in ("current", "conditional")]
        if matches:
            matches.sort(key=lambda o: o["status"] != "current")
            ranking.extend(matches[:5])
    ranking.sort(key=lambda o: (o["status"] != "current", matching.priority(o)))
    return dict(
        offers=ranking,
        suggestions=suggestions,
        hints=matcher.hints[name],
        history=matching.filtered_history(item, days, matcher.context),
    )


@app.post("/api/lookup")
def supplement(article: Article):
    result = crawler.lookup([article.name])
    if household.load().enabled:
        result["ai"] = semantic.resolve([article.name], storage.records())
    return result


@app.post("/api/refresh")
async def refresh():
    if crawler.running:
        return dict(started=False, note="Preisabruf läuft bereits.")
    if not crawler.due(True):
        return dict(started=False, note="Preise vor weniger als 5 Minuten geprüft.")
    asyncio.create_task(run_in_threadpool(crawler.refresh, manual=True))
    return dict(started=True, note="Preisabruf gestartet.")


@app.post("/api/extract")
async def extract(file: UploadFile, kind: Literal["receipt", "flyer", "list"]):
    data = await file.read(documents.MAX_BYTES + 1)
    try:
        async with ocr_gate:
            return await run_in_threadpool(
                receipt_catalogue.extract_with_catalogue, data, file.filename or "beleg.jpg", kind
            )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/imports")
def confirm(body: Import):
    try:
        if body.kind == "flyer" and not body.valid_to:
            raise ValueError("Gültigkeitsende fehlt.")
        meta = dict(observed=body.observed, valid_from=body.valid_from, valid_to=body.valid_to)
        rows = [prices.offer({**item.model_dump(), **meta}, body.shop, body.kind) for item in body.items]
        batch = storage.register(body.shop, body.kind, body.observed, rows, receipt_total=body.receipt_total)
        return {"id": batch}
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/imports/{pk}")
def positions(pk: int):
    with storage.db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM prices WHERE batch=?", (pk,))]


@app.delete("/api/imports/{pk}")
def delete_import(pk: int):
    with storage.db() as c:
        c.execute("DELETE FROM coach_rules WHERE id IN (SELECT id FROM prices WHERE batch=?)", (pk,))
        c.execute("DELETE FROM prices WHERE batch=?", (pk,))
        c.execute("DELETE FROM imports WHERE id=?", (pk,))
    return {"ok": True}


@app.post("/api/orbit/connect")
async def connect():
    try:
        url, state = await orbit.begin()
    except Exception:
        raise HTTPException(502, "Die Anmeldung bei Orbit ist zurzeit nicht verfügbar.")
    response = JSONResponse(dict(url=url))
    response.set_cookie(
        "orbit_csrf", state, max_age=600, httponly=True, secure=ORIGIN.startswith("https:"), samesite="lax"
    )
    return response


@app.get("/api/orbit/callback")
async def callback(request: Request, code: str = "", state: str = ""):
    try:
        await orbit.complete(code, state, request.cookies.get("orbit_csrf"))
        rows = await orbit.sync()
        if rows:
            asyncio.create_task(run_in_threadpool(crawler.lookup, [r["name"] for r in rows]))
        storage.save("config", dict(storage.settings(), active="orbit"))
        return RedirectResponse("/?orbit=ok")
    except Exception:
        return RedirectResponse("/?orbit=error")


@app.post("/api/orbit/sync")
async def sync():
    try:
        rows = await orbit.sync()
        if rows:
            asyncio.create_task(run_in_threadpool(crawler.lookup, [r["name"] for r in rows]))
        return dict(count=len(rows))
    except Exception:
        raise HTTPException(502, "Orbit konnte nicht synchronisiert werden. Bitte erneut verbinden.")


@app.delete("/api/orbit")
async def disconnect():
    await orbit.disconnect()
    return {"ok": True}


# Image source is a recorded retailer URL. Never accept arbitrary browser URLs or redirects.
IMAGE_HOSTS = {
    "dm.emea.cms.aldi.cx",
    "denner.imgix.net",
    "imgproxy-retcat.assets.schwarz",
    "image.migros.ch",
    "www.coop.ch",
    "www.ottos.ch",
    "media.ottos.ch",
    "api.ottos.ch",
}


@app.get("/api/image/{pk}")
async def photo(pk: int):
    with storage.db() as c:
        r = c.execute("SELECT image FROM prices WHERE id=? AND source='web'", (pk,)).fetchone()
    if not r or not r[0]:
        return Response(status_code=404)
    url = r[0]
    if urlsplit(url).netloc not in IMAGE_HOSTS:
        return Response(status_code=404)
    path = DATA / "images" / hashlib.sha256(url.encode()).hexdigest()
    path.parent.mkdir(exist_ok=True)
    headers = {"Cache-Control": "private, max-age=86400"}
    if path.exists():
        return Response(
            path.read_bytes(),
            media_type="image/" + path.with_suffix(".format").read_text(),
            headers=headers,
        )
    try:
        async with image_gate, httpx.AsyncClient(timeout=9) as client:
            async with client.stream("GET", url) as result:
                result.raise_for_status()
                data = bytearray()
                async for chunk in result.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 3500000:
                        raise ValueError()
            with Image.open(io.BytesIO(data)) as im:
                fmt = im.format.lower()
                if fmt not in ("png", "webp", "jpeg", "avif", "gif"):
                    raise ValueError()
                im.verify()
            path.with_suffix(".format").write_text(fmt)
            path.write_bytes(data)
            return Response(bytes(data), media_type="image/" + fmt, headers=headers)
    except (ValueError, OSError, httpx.HTTPError, Image.DecompressionBombError):
        return Response(status_code=404)


if key:
    app.mount("/", mcp_app)

"""OpenAI Chat Completions and Anthropic Messages. Only server configuration determines the endpoint and credentials."""

import hashlib
import ipaddress
import json
import math
import os
import re
from urllib.parse import urlsplit

import httpx

_OPENAI = "https://api.openai.com/v1"
_ANTHROPIC = "https://api.anthropic.com/v1"
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,199}")
_LOCAL = tuple(
    ipaddress.ip_network(network)
    for network in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")
)


class ProviderError(RuntimeError):
    """Safe to display. Never include the remote body, key, URL, or request data."""


def _endpoint(raw):
    # Accept plain API prefixes (including e.g. /api/v1). Credentials, URL
    # parameters, ambiguous paths and redirects must never steer a request.
    if (
        len(raw) > 2048
        or not raw.isascii()
        or any(c in raw for c in "?#@\\%")
        or re.search(r"[\x00-\x20\x7f]", raw)
    ):
        return "", "", False
    try:
        url = urlsplit(raw)
        host, port = url.hostname or "", url.port
    except ValueError:
        return "", "", False
    if (
        url.scheme not in {"https", "http"}
        or not host
        or len(host) > 253
        or port == 0
        or url.netloc.endswith(":")
        or not re.fullmatch(r"[a-z0-9.:-]+", host)
        or not re.fullmatch(r"[/A-Za-z0-9._~-]*", url.path)
        or any(part in {".", ".."} for part in url.path.split("/"))
    ):
        return "", "", False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    local = host == "localhost" or (address is not None and any(address in network for network in _LOCAL))
    if url.scheme == "http" and not local:
        return "", "", False
    # No DNS lookup for clear-text destinations, even for a localhost alias.
    target = "127.0.0.1" if host == "localhost" and url.scheme == "http" else host
    authority = f"[{target}]" if ":" in target else target
    if port and port != (443 if url.scheme == "https" else 80):
        authority += f":{port}"
    return f"{url.scheme}://{authority}{url.path.rstrip('/')}", host, local


def _settings():
    provider = os.getenv("AI_PROVIDER", "").strip().lower() or "openai"
    anthropic = provider == "anthropic"
    default_url = _ANTHROPIC if anthropic else _OPENAI
    base, host, local = _endpoint(os.getenv("AI_BASE_URL", "").strip() or default_url)
    # Claude Code takes a gateway prefix. Accept that prefix as well as a versioned endpoint.
    if base and anthropic:
        base = base.removesuffix("/v1/messages")
        if not base.endswith("/v1"):
            base += "/v1"
    elif base:
        base = base.removesuffix("/chat/completions")
        if not urlsplit(base).path and host == "api.openai.com":
            base += "/v1"
    auth = os.getenv("AI_AUTH_MODE", "").strip().lower() or "auto"
    if auth == "auto":
        auth = "x-api-key" if anthropic else "bearer"
    protocol_ok = (
        provider in {"openai", "anthropic"}
        and (auth == "bearer" or (anthropic and auth == "x-api-key"))
        and not (anthropic and host == "api.openai.com")
        and not (not anthropic and host == "api.anthropic.com")
    )
    key = os.getenv("AI_API_KEY", "").strip()
    default = os.getenv("AI_MODEL", "").strip() or ("claude-haiku-4-5" if anthropic else "gpt-5.4-nano")
    choices = [default, *(v.strip() for v in os.getenv("AI_MODELS", "").split(","))]
    models = list(dict.fromkeys(m for m in choices if _MODEL.fullmatch(m)))
    embedding = (
        ""
        if anthropic
        else os.getenv("AI_EMBED_MODEL", "text-embedding-3-small" if base == _OPENAI else "").strip()
    )
    credentials_ok = bool(re.fullmatch(r"[!-~]+", key)) if key else local
    public = {
        "configured": bool(base and protocol_ok and credentials_ok and default in models),
        "provider": provider if protocol_ok else "",
        "auth_mode": auth if protocol_ok else "",
        "models": models,
        "default_model": default if default in models else "",
        "embedding_model": embedding if _MODEL.fullmatch(embedding) else "",
        "endpoint": host,
        "namespace": hashlib.sha256(f"{provider}|{base}".encode()).hexdigest()[:24] if base else "",
    }
    return public, base, key


def config() -> dict:
    """Public model selector metadata, without secrets or a network request."""
    return _settings()[0]


def check_model(model: str) -> str:
    """Single explicitly requested diagnostic, with no household data or embeddings."""
    model = model or config()["default_model"]
    answer = chat(model, 'Antworte genau mit {"ok":true}.', {"test": "API"})
    if answer.get("ok") is not True:
        raise ProviderError("In der Testantwort fehlt die erwartete JSON-Bestätigung.")
    return model


def _finite(number):
    value = float(number)
    if not math.isfinite(value):
        raise ValueError
    return value


def _object(text):
    try:
        parsed = json.loads(text, parse_float=_finite, parse_constant=_finite)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, RecursionError):
        pass
    raise ProviderError("Der KI-Dienst hat keine gültige JSON-Antwort geliefert.")


def _post(base, key, path, body, max_bytes, *, auth="bearer"):
    headers = {"Accept": "application/json"}
    if path == "/messages":
        headers["anthropic-version"] = "2023-06-01"
    if key and auth == "x-api-key":
        headers["x-api-key"] = key
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        with (
            httpx.Client(
                timeout=httpx.Timeout(25, connect=4, write=5, pool=4),
                follow_redirects=False,
                trust_env=False,
            ) as client,
            client.stream("POST", base + path, json=body, headers=headers) as response,
        ):
            if response.status_code in (401, 403):
                raise ProviderError("Der KI-Dienst hat den Zugriff abgelehnt. Bitte API-Schlüssel prüfen.")
            if response.status_code == 404:
                raise ProviderError(
                    "KI-Endpunkt oder Modell nicht gefunden. Bitte Basis-URL und Modell-ID prüfen."
                )
            if response.status_code == 429:
                raise ProviderError("Das Anfragelimit des KI-Dienstes ist erreicht.")
            response.raise_for_status()
            data = bytearray()
            for part in response.iter_bytes():
                if len(data) + len(part) > max_bytes:
                    raise ProviderError("Die Antwort des KI-Dienstes ist zu gross.")
                data.extend(part)
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ):
        raise ProviderError("Anfrage an den KI-Dienst fehlgeschlagen.") from None
    return _object(data)


def chat(model: str, system: str, payload: dict) -> dict:
    """Request one JSON object. No tools, model substitution or automatic retries."""
    settings, base, key = _settings()
    if not settings["configured"] or model not in settings["models"]:
        raise ProviderError("Dieses KI-Modell ist nicht konfiguriert.")
    if not isinstance(system, str) or not isinstance(payload, dict):
        raise ProviderError("Ungültige Daten für die KI-Anfrage.")
    try:
        content = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ProviderError("Ungültige Daten für die KI-Anfrage.") from None
    instruction = system + "\nAntworte ausschliesslich mit einem JSON-Objekt."
    messages = [{"role": "user", "content": content}]
    body = {"model": model, "messages": messages}
    if settings["provider"] == "anthropic":
        path = "/messages"
        body.update(system=instruction, max_tokens=2048)
    else:
        path = "/chat/completions"
        messages.insert(0, {"role": "system", "content": instruction})
        if base == _OPENAI:
            body["response_format"] = {"type": "json_object"}
    answer = _post(base, key, path, body, 1024 * 1024, auth=settings["auth_mode"])
    try:
        if path == "/messages":
            if answer.get("stop_reason") != "end_turn" or answer.get("role", "assistant") != "assistant":
                raise ProviderError("Claude konnte die Antwort nicht abschliessen.")
            text = answer["content"]
            if not isinstance(text, list) or any(
                part.get("type") not in {"text", "thinking", "redacted_thinking"} for part in text
            ):
                raise ProviderError("Claude lieferte eine unerwartete Antwort.")
        else:
            choice = answer["choices"][0]
            message = choice["message"]
            if (
                choice.get("finish_reason") not in (None, "stop")
                or message.get("refusal")
                or message.get("tool_calls")
            ):
                raise ProviderError("Das KI-Modell konnte die Antwort nicht abschliessen.")
            text = message["content"]
        if isinstance(text, list):
            text = "".join(part["text"] for part in text if part.get("type") == "text")
        text = text.strip()
        fence = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", text, re.IGNORECASE | re.DOTALL)
        return _object(fence[1] if fence else text)
    except (KeyError, IndexError, AttributeError, TypeError):
        raise ProviderError("Der KI-Dienst lieferte keine lesbare Antwort.") from None


def embed(texts: list[str]) -> list[list[float]]:
    """Restore the original input order and return unit vectors of one common dimension."""
    if not isinstance(texts, list) or any(not isinstance(t, str) or not t.strip() for t in texts):
        raise ProviderError("Ungültige Texte für die Vektorsuche.")
    if not texts:
        return []
    settings, base, key = _settings()
    model = settings["embedding_model"]
    if not settings["configured"] or not model:
        raise ProviderError("Kein Modell für die Vektorsuche konfiguriert.")
    result = []
    dimension = None
    for start in range(0, len(texts), 64):
        batch = texts[start : start + 64]
        answer = _post(base, key, "/embeddings", {"model": model, "input": batch}, 16 * 1024 * 1024)
        try:
            records = answer["data"]
            if not isinstance(records, list) or len(records) != len(batch):
                raise ValueError
            ordered = [None] * len(batch)
            for record in records:
                pos, vector = record["index"], record["embedding"]
                if type(pos) is not int or not 0 <= pos < len(batch) or ordered[pos] is not None:
                    raise ValueError
                if not isinstance(vector, list) or not vector or len(vector) > 32768:
                    raise ValueError
                dimension = dimension or len(vector)
                if len(vector) != dimension or any(type(v) not in (int, float) for v in vector):
                    raise ValueError
                length = math.hypot(*vector)
                if not math.isfinite(length) or length <= 0:
                    raise ValueError
                ordered[pos] = [v / length for v in vector]
            result.extend(ordered)
        except (TypeError, ValueError, KeyError, OverflowError):
            raise ProviderError("Der KI-Dienst hat ungültige Vektoren geliefert.") from None
    return result

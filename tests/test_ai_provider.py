"""Offline tests. No credentials, network calls or external inference."""

import json
import math

import httpx
import pytest

import ai_provider as ai

DEFAULT = "gpt-4.1-mini"
KEY = "test-only-placeholder"


@pytest.fixture(autouse=True)
def provider(monkeypatch):
    for name in ("AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "AI_MODELS", "AI_EMBED_MODEL"):
        monkeypatch.delenv(name, raising=False)
    requests, responses = [], []
    real = httpx.Client

    def respond(request):
        requests.append(request)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def client(**kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        assert kwargs["timeout"].connect <= 5 and kwargs["timeout"].read <= 30
        return real(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(ai.httpx, "Client", client)
    return requests, responses


def completion(content, reason="stop"):
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}, "finish_reason": reason}]}
    )


def vectors(*values):
    return httpx.Response(200, json={"data": [{"index": i, "embedding": v} for i, v in values]})


def test_default_off_and_no_network(provider):
    requests, _ = provider
    cfg = ai.config()
    assert not cfg["configured"] and cfg["models"] == [DEFAULT]
    assert cfg["default_model"] == DEFAULT and cfg["embedding_model"] == "text-embedding-3-small"
    assert cfg["endpoint"] == "api.openai.com"
    with pytest.raises(ai.ProviderError):
        ai.chat(DEFAULT, "system", {})
    with pytest.raises(ai.ProviderError):
        ai.embed(["Milch"])
    assert ai.embed([]) == [] and requests == []


def test_custom_models_namespace_and_disabled_embeddings(monkeypatch, provider):
    requests, _ = provider
    monkeypatch.setenv("AI_BASE_URL", "https://service.example:8443/team/v1/")
    monkeypatch.setenv("AI_MODEL", "custom/default:2")
    monkeypatch.setenv("AI_MODELS", "custom/default:2, test-fast, , test-fast, bad name")
    assert not ai.config()["configured"]
    monkeypatch.setenv("AI_API_KEY", KEY)
    cfg = ai.config()
    assert cfg["configured"] and cfg["embedding_model"] == ""
    assert cfg["endpoint"] == "service.example" and "team" not in str(cfg) and KEY not in str(cfg)
    assert cfg["models"] == ["custom/default:2", "test-fast"]
    with pytest.raises(ai.ProviderError):
        ai.embed(["Milch"])
    with pytest.raises(ai.ProviderError):
        ai.chat("unapproved", "system", {})
    monkeypatch.setenv("AI_API_KEY", "rotation")
    monkeypatch.setenv("AI_BASE_URL", "https://service.example:8443/team/v1")
    assert ai.config()["namespace"] == cfg["namespace"]
    monkeypatch.setenv("AI_BASE_URL", "https://service.example:8443/other/v1")
    assert ai.config()["namespace"] != cfg["namespace"] and requests == []


@pytest.mark.parametrize(
    "url",
    [
        "http://ai.example/v1",
        "http://8.8.8.8/v1",
        "http://169.254.169.254/v1",
        "http://[::]/v1",
        "http://0.0.0.0/v1",
        "ftp://10.0.0.1/v1",
        "http://localhost.example/v1",
        "https://user:secret@ai.example/v1",
        "https://ai.example:invalid/v1",
        "https://ai.example/v1?key=secret",
        "https://ai.example/v1#secret",
        "https://ai.example/../v1",
        "https://ai.example\\@localhost/v1",
    ],
)
def test_unsafe_urls_do_not_send_data(monkeypatch, provider, url):
    monkeypatch.setenv("AI_BASE_URL", url)
    monkeypatch.setenv("AI_API_KEY", KEY)
    assert not ai.config()["configured"] and "secret" not in str(ai.config())
    with pytest.raises(ai.ProviderError):
        ai.chat(DEFAULT, "system", {})
    assert not provider[0]


@pytest.mark.parametrize(
    "host", ["localhost", "127.0.0.1", "10.0.5.9", "172.18.2.1", "192.168.1.7", "[::1]"]
)
def test_explicit_local_endpoint_without_credentials(monkeypatch, provider, host):
    requests, responses = provider
    monkeypatch.setenv("AI_BASE_URL", f"http://{host}:11434/v1/")
    monkeypatch.setenv("AI_MODELS", "local:7b")
    assert ai.config()["configured"]
    responses.append(completion('```json\n{"matches": []}\n```'))
    assert ai.chat("local:7b", "Prüfe.", {}) == {"matches": []}
    [request] = requests
    assert "authorization" not in request.headers and request.url.path == "/v1/chat/completions"
    assert "response_format" not in json.loads(request.content)


def test_cloud_chat_request_shape_and_no_model_override(monkeypatch, provider):
    requests, responses = provider
    monkeypatch.setenv("AI_API_KEY", KEY)
    monkeypatch.setenv("AI_MODELS", "gpt-4.1")
    monkeypatch.setenv("AI_EMBED_MODEL", "")
    assert ai.config()["embedding_model"] == ""
    responses.append(completion([{"type": "text", "text": '{"items":[]}'}]))
    payload = {"model": "not-approved", "name": "Rüebli"}
    assert ai.chat("gpt-4.1", "Nur Artikel prüfen.", payload) == {"items": []}
    [request] = requests
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer " + KEY
    body = json.loads(request.content)
    assert body["model"] == "gpt-4.1" and body["response_format"] == {"type": "json_object"}
    system, user = body["messages"]
    assert system["role"] == "system" and "JSON" in system["content"]
    assert user["role"] == "user" and json.loads(user["content"]) == payload
    assert KEY not in str(body)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(307, headers={"Location": "https://other.example/v1"}),
        httpx.Response(401, text="sensitive"),
        httpx.Response(429),
        httpx.Response(500),
        httpx.ReadTimeout("sensitive"),
        httpx.Response(200, text="sensitive"),
        httpx.Response(200, content=b"*" * (1024 * 1024 + 1)),
        httpx.Response(200, json={"choices": []}),
        completion("[]"),
        completion("not JSON"),
        completion('{"value": NaN}'),
        completion("{}", "length"),
    ],
)
def test_errors_safe_and_no_retries(monkeypatch, provider, response, caplog):
    requests, responses = provider
    monkeypatch.setenv("AI_API_KEY", KEY)
    responses.append(response)
    with pytest.raises(ai.ProviderError) as err:
        ai.chat(DEFAULT, "sensitive", {"data": "sensitive"})
    assert len(requests) == 1
    assert all(word not in str(err.value) + caplog.text for word in ("sensitive", KEY))


def test_vector_order_normalization_and_batches(monkeypatch, provider):
    requests, responses = provider
    monkeypatch.setenv("AI_BASE_URL", "https://example.org/openai/v1")
    monkeypatch.setenv("AI_API_KEY", KEY)
    monkeypatch.setenv("AI_EMBED_MODEL", "multilingual/v2")
    responses.append(vectors(*[(i, [i, 1]) for i in reversed(range(64))]))
    responses.append(vectors((0, [3, 4])))
    texts = [f"Artikel {i}" for i in range(65)]
    rows = ai.embed(texts)
    assert len(rows) == 65 and rows[0] == [0, 1] and rows[64] == [0.6, 0.8]
    assert all(math.isclose(math.hypot(*row), 1) for row in rows)
    assert len(requests) == 2
    for req, batch in zip(requests, (texts[:64], texts[64:]), strict=True):
        assert str(req.url) == "https://example.org/openai/v1/embeddings"
        assert json.loads(req.content) == {"model": "multilingual/v2", "input": batch}


@pytest.mark.parametrize(
    "response",
    [
        vectors((0, [1])),
        vectors((0, [1]), (0, [2])),
        vectors((0, [1]), (2, [2])),
        vectors((0, [1]), (-1, [2])),
        vectors((False, [1]), (1, [2])),
        vectors((0, [1]), (1, ["2"])),
        vectors((0, [1]), (1, [False])),
        vectors((0, [1]), (1, [2, 3])),
        vectors((0, []), (1, [])),
        vectors((0, [0]), (1, [1])),
        httpx.Response(200, text='{"data":[{"index":0,"embedding":[1e999]},{"index":1,"embedding":[1]}]}'),
    ],
)
def test_reject_invalid_embeddings(monkeypatch, provider, response):
    monkeypatch.setenv("AI_API_KEY", KEY)
    provider[1].append(response)
    with pytest.raises(ai.ProviderError):
        ai.embed(["Milch", "Mehl"])

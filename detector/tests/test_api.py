import threading
import time

import pytest
from fastapi.testclient import TestClient

from skillproof_detector.errors import ModelCheckError
from skillproof_detector.main import create_app
from skillproof_detector.pinned import CODE_MODEL, TEXT_MODEL
from skillproof_detector.settings import Settings
from tests.fakes import SlowClassifier, TableClassifier, code_detector, text_detector

TOKEN = "test-service-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECRET_CONTENT = "секретное_содержимое_работы"


def settings(model: str, **kw) -> Settings:
    base = {"model": model, "service_token": TOKEN, "load_retry_s": 0.05}
    base.update(kw)
    return Settings(**base)


def wait_status(client: TestClient, status: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get("/health").json()
        if body["status"] == status or time.monotonic() > deadline:
            return body
        time.sleep(0.01)


@pytest.fixture
def code_client():
    clf = TableClassifier({11: 0.2, 12: 0.8})
    app = create_app(settings("code"), loader=lambda s: code_detector(clf), self_test=lambda d: 0.5)
    with TestClient(app) as client:
        assert wait_status(client, "ready")["status"] == "ready"
        yield client


@pytest.fixture
def text_client():
    clf = TableClassifier({11: 0.3, 19: 0.3})
    app = create_app(settings("text"), loader=lambda s: text_detector(clf), self_test=lambda d: 0.5)
    with TestClient(app) as client:
        assert wait_status(client, "ready")["status"] == "ready"
        yield client


def test_health_ready_payload(code_client):
    response = code_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "model": "code",
        "model_id": CODE_MODEL.model_id,
        "revision": CODE_MODEL.revision,
        "algorithm_version": "code-v1",
    }


def test_code_detect_contract(code_client):
    body = {
        "kind": "code",
        "files": [
            {"path": "app/main.py", "language": "python", "content": "x " * 100},
            {"path": "src/Main.java", "language": "java", "content": "ab " * 300},
        ],
    }
    response = code_client.post("/v1/detect", json=body, headers=AUTH | {"X-Request-ID": "req-1"})
    assert response.status_code == 200, response.text
    assert response.headers["X-Request-ID"] == "req-1"
    data = response.json()
    assert data["probability"] == pytest.approx(0.65)
    assert data["model_id"] == CODE_MODEL.model_id
    assert data["revision"] == CODE_MODEL.revision
    assert data["algorithm_version"] == "code-v1"
    assert data["tokens"] == 400 and data["windows"] == 2
    assert data["files"] == [
        {"path": "app/main.py", "language": "python", "tokens": 100, "windows": 1, "probability": pytest.approx(0.2)},
        {"path": "src/Main.java", "language": "java", "tokens": 300, "windows": 1, "probability": pytest.approx(0.8)},
    ]


def test_text_detect_contract(text_client):
    response = text_client.post("/v1/detect", json={"kind": "text", "text": "# Заголовок\n\nab abc"}, headers=AUTH)
    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {
        "probability",
        "model_id",
        "revision",
        "algorithm_version",
        "chars_in",
        "chars_used",
        "tokens_total",
        "tokens_used",
        "windows",
        "truncated",
        "truncation_reason",
    }
    assert data["probability"] == pytest.approx(0.3)
    assert data["model_id"] == TEXT_MODEL.model_id and data["algorithm_version"] == "text-v1"
    assert data["chars_in"] == data["chars_used"] == 19
    assert data["tokens_total"] == data["tokens_used"] == 3
    assert data["truncated"] is False and data["truncation_reason"] is None


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {TOKEN}"}])
def test_auth_required(code_client, headers):
    response = code_client.post("/v1/detect", json={"kind": "code", "files": []}, headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_kind_mismatch(code_client):
    response = code_client.post("/v1/detect", json={"kind": "text", "text": "abc"}, headers=AUTH)
    assert response.status_code == 400
    assert response.json()["code"] == "kind_mismatch"


def test_empty_input(code_client, text_client):
    r1 = code_client.post("/v1/detect", json={"kind": "code", "files": []}, headers=AUTH)
    r2 = code_client.post(
        "/v1/detect",
        json={"kind": "code", "files": [{"path": "a.py", "language": "python", "content": " \n"}]},
        headers=AUTH,
    )
    r3 = text_client.post("/v1/detect", json={"kind": "text", "text": "```\n---\n"}, headers=AUTH)
    for response in (r1, r2, r3):
        assert response.status_code == 422
        assert response.json()["code"] == "empty_input"


def test_invalid_body(code_client):
    response = code_client.post(
        "/v1/detect",
        json={"kind": "code", "files": [{"path": "a.rb", "language": "ruby", "content": "x"}]},
        headers=AUTH,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert code_client.post("/v1/detect", content=b"{", headers=AUTH).status_code == 422


def test_limits():
    clf = TableClassifier({11: 0.5})
    app = create_app(
        settings("code", max_files=2, max_total_chars=10), loader=lambda s: code_detector(clf), self_test=lambda d: 0.5
    )
    file = {"path": "a.py", "language": "python", "content": "x"}
    with TestClient(app) as client:
        wait_status(client, "ready")
        too_many = client.post("/v1/detect", json={"kind": "code", "files": [file] * 3}, headers=AUTH)
        too_long = client.post(
            "/v1/detect", json={"kind": "code", "files": [{**file, "content": "x" * 11}]}, headers=AUTH
        )
        ok = client.post("/v1/detect", json={"kind": "code", "files": [file] * 2}, headers=AUTH)
    assert too_many.status_code == 413 and too_many.json()["code"] == "too_large"
    assert too_long.status_code == 413 and too_long.json()["code"] == "too_large"
    assert ok.status_code == 200


def test_disabled_does_not_load():
    calls = []
    app = create_app(settings("text", enabled=False), loader=lambda s: calls.append(1), self_test=lambda d: 0.5)
    with TestClient(app) as client:
        health = client.get("/health")
        detect = client.post("/v1/detect", json={"kind": "text", "text": "abc"}, headers=AUTH)
    assert health.status_code == 503 and health.json()["status"] == "disabled"
    assert detect.status_code == 503 and detect.json()["code"] == "model_unavailable"
    assert calls == []


def test_missing_service_token_is_an_error():
    app = create_app(settings("code", service_token=""), loader=lambda s: None, self_test=lambda d: 0.5)
    with TestClient(app) as client:
        health = client.get("/health").json()
        detect = client.post("/v1/detect", json={"kind": "code", "files": []}, headers={"Authorization": "Bearer "})
    assert health["status"] == "error" and "DETECTOR_SERVICE_TOKEN" in health["reason"]
    assert detect.status_code == 401


def test_load_failure_is_reported_safely_and_retried():
    attempts = []
    clf = TableClassifier({11: 0.5})

    def flaky(_settings):
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("/models/hub/secret-path?token=hf_abc failed")
        if len(attempts) == 2:
            raise ModelCheckError("sha256 mismatch after re-download: model.safetensors")
        return code_detector(clf)

    app = create_app(settings("code", load_retry_s=0.3), loader=flaky, self_test=lambda d: 0.5)
    with TestClient(app) as client:
        first = wait_status(client, "error")
        assert first["reason"] == "model load failed: OSError"
        unavailable = client.post("/v1/detect", json={"kind": "code", "files": []}, headers=AUTH)
        second = client.get("/health").json()
        ready = wait_status(client, "ready")
    assert client.get  # client closed cleanly
    assert unavailable.status_code in (422, 503)  # empty body may be validated before readiness
    assert "hf_abc" not in str(first) and "secret-path" not in str(second)
    assert ready["status"] == "ready" and len(attempts) == 3


def test_not_ready_returns_model_unavailable():
    release = threading.Event()

    def slow_loader(_settings):
        release.wait(5)
        return code_detector(TableClassifier({11: 0.5}))

    app = create_app(settings("code"), loader=slow_loader, self_test=lambda d: 0.5)
    file = {"path": "a.py", "language": "python", "content": "x"}
    with TestClient(app) as client:
        health = client.get("/health")
        detect = client.post("/v1/detect", json={"kind": "code", "files": [file]}, headers=AUTH)
        release.set()
    assert health.status_code == 503 and health.json()["status"] == "loading"
    assert detect.status_code == 503 and detect.json()["code"] == "model_unavailable"


def test_self_test_failure_keeps_service_not_ready():
    def bad_self_test(_detector):
        raise ValueError("probability is not finite")

    app = create_app(settings("code"), loader=lambda s: code_detector(TableClassifier({})), self_test=bad_self_test)
    with TestClient(app) as client:
        health = wait_status(client, "error")
    assert health["reason"] == "model load failed: ValueError"


def test_timeout_returns_inference_failed_and_service_recovers():
    release = threading.Event()
    clf = SlowClassifier({11: 0.5}, release)
    app = create_app(settings("text", timeout_s=0.2), loader=lambda s: text_detector(clf), self_test=lambda d: 0.5)
    with TestClient(app) as client:
        wait_status(client, "ready")
        slow = client.post("/v1/detect", json={"kind": "text", "text": "x"}, headers=AUTH)
        assert clf.interrupted
        release.set()
        time.sleep(0.1)
        fast = client.post("/v1/detect", json={"kind": "text", "text": "x"}, headers=AUTH)
    assert slow.status_code == 500 and slow.json()["code"] == "inference_failed"
    assert "timed out" in slow.json()["detail"]
    assert fast.status_code == 200


def test_model_failure_is_500_inference_failed():
    def broken(input_ids, attention_mask):
        raise RuntimeError(SECRET_CONTENT)

    detector = code_detector(TableClassifier({11: 0.5}))
    detector._classify = broken
    app = create_app(settings("code"), loader=lambda s: detector, self_test=lambda d: 0.5)
    with TestClient(app) as client:
        wait_status(client, "ready")
        response = client.post(
            "/v1/detect",
            json={"kind": "code", "files": [{"path": "a.py", "language": "python", "content": "x"}]},
            headers=AUTH,
        )
    assert response.status_code == 500
    assert response.json() == {"code": "inference_failed", "detail": "inference failed"}


def test_logs_have_no_content_or_secrets(code_client, capsys):
    capsys.readouterr()
    code_client.post(
        "/v1/detect",
        json={"kind": "code", "files": [{"path": "a.py", "language": "python", "content": f"x {SECRET_CONTENT}"}]},
        headers=AUTH,
    )
    code_client.post("/v1/detect", json={"kind": "code", "files": []}, headers={"Authorization": "Bearer nope"})
    out = capsys.readouterr().out
    assert '"event": "detect.done"' in out
    assert SECRET_CONTENT not in out and TOKEN not in out and "nope" not in out

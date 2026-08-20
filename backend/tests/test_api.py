from app.main import app
from fastapi.testclient import TestClient

from tests.pdf_utils import make_minimal_pdf

client = TestClient(app)

TEST_API_KEY = "test-secret-key-123"


def test_api_key_required_when_configured(monkeypatch):
    class FakeSettings:
        api_key = TEST_API_KEY

    monkeypatch.setattr("app.auth.get_settings", lambda: FakeSettings())

    no_key = client.get("/api/documents")
    assert no_key.status_code == 401

    wrong = client.get("/api/documents", headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401

    ok = client.get("/api/documents", headers={"Authorization": f"Bearer {TEST_API_KEY}"})
    assert ok.status_code == 200

    ok_header = client.get("/api/documents", headers={"X-API-Key": TEST_API_KEY})
    assert ok_header.status_code == 200

    # /health stays open so uptime monitors and the frontend boot work.
    assert client.get("/health").status_code == 200


def test_require_api_key_noop_when_not_configured(monkeypatch):
    class NoKeySettings:
        api_key = ""

    monkeypatch.setattr("app.auth.get_settings", lambda: NoKeySettings())
    assert client.get("/api/documents").status_code == 200


def _upload_ready(name, text, title):
    """Upload a PDF and return (document_id, chunk_count) once status is ready."""
    up = client.post(
        "/api/documents/upload",
        files={"file": (name, make_minimal_pdf(text), "application/pdf")},
        data={"title": title},
    )
    assert up.status_code == 202
    body = up.json()
    assert body["status"] == "processing"
    detail = client.get(f"/api/documents/{body['document_id']}").json()
    assert detail["status"] == "ready", f"expected ready, got {detail['status']}"
    return body["document_id"], detail["chunk_count"]


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["auth_required"] is False


def test_root_serves_frontend():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "SupportIQ" in resp.text


def test_frontend_assets_are_served():
    css = client.get("/styles.css")
    assert css.status_code == 200
    js = client.get("/app.js")
    assert js.status_code == 200


def test_chat_returns_mock_reply():
    resp = client.post(
        "/api/chat",
        json={"message": "hi", "history": []},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"].startswith("[mock]")
    assert body["provider"] == "MockProvider"


def test_upload_pdf_ingests_and_stores():
    doc_id, chunks = _upload_ready(
        "policy.pdf",
        ["Refund policy text."] * 20,
        "Refund Policy",
    )
    assert chunks >= 1
    client.delete(f"/api/documents/{doc_id}")


def test_chat_returns_retrieved_sources():
    doc_id, _ = _upload_ready(
        "policies.pdf",
        ["Refunds are available within 30 days of purchase."] * 30,
        "Policies",
    )
    try:
        resp = client.post(
            "/api/chat",
            json={"message": "Can I get a refund?", "top_k": 3},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["reply"].startswith("[mock]")
        assert body["sources"], "expected retrieved context sources"
        assert any("refund" in s["content"].lower() for s in body["sources"])
    finally:
        client.delete(f"/api/documents/{doc_id}")


def test_chat_stream_emits_sse_events():
    doc_id, _ = _upload_ready(
        "policies.pdf",
        ["Refunds are available within 30 days of purchase."] * 30,
        "Policies",
    )
    try:
        resp = client.post(
            "/api/chat/stream",
            json={"message": "Can I get a refund?", "top_k": 3},
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        text = resp.text

        assert "event: sources" in text
        assert '"sources"' in text
        assert "event: token" in text
        assert "event: done" in text
        assert '"latency_ms"' in text
    finally:
        client.delete(f"/api/documents/{doc_id}")


def test_chat_returns_502_on_provider_error(monkeypatch):
    class FailingProvider:
        def name(self):
            return "failing"

        async def generate(self, messages):
            raise RuntimeError("quota exceeded")

        async def generate_stream(self, messages):
            yield "x"
            raise RuntimeError("quota exceeded")

    monkeypatch.setattr("app.api.chat.get_llm_provider", lambda: FailingProvider())

    resp = client.post("/api/chat", json={"message": "hi"})
    assert resp.status_code == 502
    assert "quota exceeded" in resp.json()["detail"]

    stream = client.post("/api/chat/stream", json={"message": "hi"})
    assert stream.status_code == 200
    assert "event: error" in stream.text
    assert "quota exceeded" in stream.text


def test_document_scoping_restricts_retrieval():
    refund_id, _ = _upload_ready(
        "refund.pdf",
        ["Refund policy applies within 30 days."] * 30,
        "Refund",
    )
    shipping_id, _ = _upload_ready(
        "shipping.pdf",
        ["Standard shipping takes 3 to 5 business days."] * 30,
        "Shipping",
    )
    try:
        scoped = client.post(
            "/api/chat",
            json={"message": "how fast is shipping?", "top_k": 5, "document_ids": [shipping_id]},
        ).json()
        assert scoped["sources"]
        assert all(s["document_id"] == shipping_id for s in scoped["sources"])

        other = client.post(
            "/api/chat",
            json={"message": "how fast is shipping?", "top_k": 5, "document_ids": [refund_id]},
        ).json()
        assert other["sources"]
        assert all(s["document_id"] == refund_id for s in other["sources"])
    finally:
        client.delete(f"/api/documents/{refund_id}")
        client.delete(f"/api/documents/{shipping_id}")


def test_document_management_lifecycle():
    doc_id, chunk_count = _upload_ready(
        "manage-me.pdf",
        ["Lifecycle document content."] * 20,
        "Manage Me",
    )

    listed = client.get("/api/documents").json()
    assert listed["total"] >= 1
    match = next(d for d in listed["documents"] if d["id"] == doc_id)
    assert match["title"] == "Manage Me"
    assert match["chunk_count"] == chunk_count
    assert match["status"] == "ready"

    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["filename"] == "manage-me.pdf"

    chunks = client.get(f"/api/documents/{doc_id}/chunks").json()
    assert len(chunks) == chunk_count
    assert all(c["document_id"] == doc_id for c in chunks)

    missing = client.get("/api/documents/does-not-exist")
    assert missing.status_code == 404

    deleted = client.delete(f"/api/documents/{doc_id}")
    assert deleted.status_code == 204

    gone = client.get(f"/api/documents/{doc_id}")
    assert gone.status_code == 404

    after = client.get("/api/documents").json()
    assert all(d["id"] != doc_id for d in after["documents"])

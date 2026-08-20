from app.main import app
from fastapi.testclient import TestClient

from tests.pdf_utils import make_minimal_pdf

client = TestClient(app)


def test_conversation_lifecycle():
    created = client.post(
        "/api/conversations",
        json={"title": "My Chat"},
    )
    assert created.status_code == 200
    conv_id = created.json()["id"]

    listed = client.get("/api/conversations").json()
    assert any(c["id"] == conv_id for c in listed)

    detail = client.get(f"/api/conversations/{conv_id}").json()
    assert detail["messages"] == []

    missing = client.get("/api/conversations/nope")
    assert missing.status_code == 404

    deleted = client.delete(f"/api/conversations/{conv_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/conversations/{conv_id}").status_code == 404


def test_chat_persists_messages_to_conversation():
    conv_id = client.post("/api/conversations", json={}).json()["id"]
    upload = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "policies.pdf",
                make_minimal_pdf(["Refunds are available within 30 days."] * 30),
                "application/pdf",
            )
        },
        data={"title": "Policies"},
    ).json()
    try:
        resp = client.post(
            "/api/chat",
            json={"message": "Can I get a refund?", "history": [], "conversation_id": conv_id},
        )
        assert resp.status_code == 200

        detail = client.get(f"/api/conversations/{conv_id}").json()
        roles = [m["role"] for m in detail["messages"]]
        assert roles == ["user", "assistant"]
        assert detail["messages"][0]["content"] == "Can I get a refund?"
        assert detail["messages"][1]["content"].startswith("[mock]")
    finally:
        client.delete(f"/api/conversations/{conv_id}")
        client.delete(f"/api/documents/{upload['document_id']}")

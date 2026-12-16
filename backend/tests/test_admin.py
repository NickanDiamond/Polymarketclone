"""Admin ingest endpoint: auth only. The actual ingestion is monkeypatched
out so this never makes a live network call during tests — that's what
tests/test_ingest.py's parse_* unit tests are for.
"""

from tests.conftest import auth_headers


def _register(client, email, username):
    resp = client.post("/api/auth/register", json={
        "email": email, "username": username, "password": "supersecret1",
    })
    assert resp.status_code == 201
    return resp.json()


def _make_admin(db_session, email):
    from app.models import User
    user = db_session.query(User).filter(User.email == email).first()
    user.is_admin = True
    db_session.commit()


def test_ingest_requires_admin(client):
    reg = _register(client, "ingest-user@example.com", "ingestuser")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    resp = client.post("/api/admin/ingest/run", headers=headers)
    assert resp.status_code == 403


def test_ingest_requires_auth_at_all(client):
    resp = client.post("/api/admin/ingest/run")
    assert resp.status_code == 401


def test_admin_can_trigger_ingest(client, db_session, monkeypatch):
    called = {}

    def fake_run_full_ingest(db):
        called["ran"] = True
        return {"polymarket": 3, "kalshi": 2, "errors": []}

    monkeypatch.setattr("app.routers.admin.run_full_ingest", fake_run_full_ingest)

    admin = _register(client, "ingest-admin@example.com", "ingestadmin")
    _make_admin(db_session, "ingest-admin@example.com")
    headers = auth_headers(client, "ingest-admin@example.com", "supersecret1")

    resp = client.post("/api/admin/ingest/run", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {"polymarket": 3, "kalshi": 2, "errors": []}
    assert called.get("ran") is True

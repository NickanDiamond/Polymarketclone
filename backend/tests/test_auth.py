def test_register_and_me(client):
    resp = client.post("/api/auth/register", json={
        "email": "nick@example.com", "username": "nick", "password": "supersecret1",
    })
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["email"] == "nick@example.com"
    assert body["user"]["balance"] == 1000.0  # settings.starting_balance default

    token = body["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "nick"


def test_duplicate_email_rejected(client):
    payload = {"email": "dupe@example.com", "username": "dupe1", "password": "supersecret1"}
    assert client.post("/api/auth/register", json=payload).status_code == 201

    payload2 = {"email": "dupe@example.com", "username": "dupe2", "password": "supersecret1"}
    resp = client.post("/api/auth/register", json=payload2)
    assert resp.status_code == 400


def test_login_wrong_password(client):
    client.post("/api/auth/register", json={
        "email": "wp@example.com", "username": "wp", "password": "supersecret1",
    })
    resp = client.post("/api/auth/login", json={"email": "wp@example.com", "password": "nope12345"})
    assert resp.status_code == 401


def test_me_requires_token(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401

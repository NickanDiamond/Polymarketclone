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


def test_only_admin_can_create_market(client, db_session):
    reg = _register(client, "user1@example.com", "user1")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    resp = client.post("/api/markets", json={"title": "Will it snow?"}, headers=headers)
    assert resp.status_code == 403

    _make_admin(db_session, "user1@example.com")
    headers = auth_headers(client, "user1@example.com", "supersecret1")
    resp = client.post("/api/markets", json={"title": "Will it snow?"}, headers=headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["slug"] == "will-it-snow"
    assert body["implied_yes_prob"] == 0.5  # empty pool defaults to a coin flip


def test_place_bet_moves_price_and_balance(client, db_session):
    admin = _register(client, "admin2@example.com", "admin2")
    _make_admin(db_session, "admin2@example.com")
    admin_headers = auth_headers(client, "admin2@example.com", "supersecret1")

    market = client.post("/api/markets", json={"title": "Rain tomorrow?"}, headers=admin_headers).json()

    bettor = _register(client, "bettor@example.com", "bettor")
    bettor_headers = {"Authorization": f"Bearer {bettor['access_token']}"}

    resp = client.post("/api/bets", json={
        "market_id": market["id"], "side": "YES", "stake": 100,
    }, headers=bettor_headers)
    assert resp.status_code == 201
    bet = resp.json()
    assert bet["price_at_bet"] == 0.5  # first bet into an empty pool

    me = client.get("/api/auth/me", headers=bettor_headers).json()
    assert me["balance"] == 900.0

    updated_market = client.get(f"/api/markets/{market['id']}").json()
    assert updated_market["yes_pool"] == 100.0
    assert updated_market["implied_yes_prob"] == 1.0  # only YES money in the pool so far


def test_insufficient_balance_rejected(client, db_session):
    admin = _register(client, "admin3@example.com", "admin3")
    _make_admin(db_session, "admin3@example.com")
    admin_headers = auth_headers(client, "admin3@example.com", "supersecret1")
    market = client.post("/api/markets", json={"title": "Big spender?"}, headers=admin_headers).json()

    bettor = _register(client, "poor@example.com", "poor")
    headers = {"Authorization": f"Bearer {bettor['access_token']}"}
    resp = client.post("/api/bets", json={
        "market_id": market["id"], "side": "YES", "stake": 999999,
    }, headers=headers)
    assert resp.status_code == 400


def test_resolve_market_pays_out_pari_mutuel(client, db_session):
    admin = _register(client, "admin4@example.com", "admin4")
    _make_admin(db_session, "admin4@example.com")
    admin_headers = auth_headers(client, "admin4@example.com", "supersecret1")
    market = client.post("/api/markets", json={"title": "Will YES win?"}, headers=admin_headers).json()

    winner = _register(client, "winner@example.com", "winner")
    loser = _register(client, "loser@example.com", "loser")
    winner_headers = {"Authorization": f"Bearer {winner['access_token']}"}
    loser_headers = {"Authorization": f"Bearer {loser['access_token']}"}

    client.post("/api/bets", json={"market_id": market["id"], "side": "YES", "stake": 100}, headers=winner_headers)
    client.post("/api/bets", json={"market_id": market["id"], "side": "NO", "stake": 100}, headers=loser_headers)

    resolve = client.post(f"/api/markets/{market['id']}/resolve", json={"outcome": "YES"}, headers=admin_headers)
    assert resolve.status_code == 200
    assert resolve.json()["status"] == "RESOLVED"

    # Total pool = 200, minus 2% platform fee = 196, all to the single YES bettor.
    winner_me = client.get("/api/auth/me", headers=winner_headers).json()
    assert winner_me["balance"] == 900.0 + 196.0  # started with 1000, staked 100, won 196

    loser_me = client.get("/api/auth/me", headers=loser_headers).json()
    assert loser_me["balance"] == 900.0  # staked 100, got nothing back

    # Can't resolve twice.
    resp = client.post(f"/api/markets/{market['id']}/resolve", json={"outcome": "YES"}, headers=admin_headers)
    assert resp.status_code == 400

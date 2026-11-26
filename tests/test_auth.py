"""PIN login: phones need the PIN, the PC doesn't, proxied requests count as phones."""
import pytest
from fastapi.testclient import TestClient

from server import auth


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "CONFIG", tmp_path / "server.toml")
    monkeypatch.setattr(auth, "SESSIONS", tmp_path / "sessions.json")
    auth._fails.clear()
    from server.app import app
    return app


def remote(app):
    return TestClient(app, client=("192.168.1.50", 50000))


def local(app):
    return TestClient(app, client=("127.0.0.1", 50000))


def test_pc_needs_no_pin(client):
    r = local(client).get("/api/me").json()
    assert r["authed"] and r["local"]
    assert local(client).get("/api/info").status_code == 200


def test_phone_blocked_without_pin(client):
    c = remote(client)
    assert c.get("/api/me").json()["authed"] is False
    assert c.get("/api/status").status_code == 401
    assert c.post("/api/run", json={"kind": "daily"}).status_code == 401
    assert c.post("/api/login", json={"pin": "1234"}).status_code == 401  # no PIN set yet


def test_proxied_localhost_counts_as_phone(client):
    c = local(client)
    r = c.get("/api/status", headers={"X-Forwarded-For": "100.64.0.2"})
    assert r.status_code == 401


def test_only_pc_can_set_pin(client):
    assert remote(client).post("/api/pin", json={"pin": "4321"}).status_code == 401
    assert local(client).post("/api/pin", json={"pin": "12"}).status_code == 400
    assert local(client).post("/api/pin", json={"pin": "4321"}).status_code == 200
    assert "4321" not in auth.CONFIG.read_text()  # stored hashed


def test_phone_login_flow(client):
    local(client).post("/api/pin", json={"pin": "4321"})
    c = remote(client)
    assert c.post("/api/login", json={"pin": "0000"}).status_code == 401
    assert c.post("/api/login", json={"pin": "4321"}).status_code == 200
    assert c.get("/api/me").json()["authed"] is True
    assert c.get("/api/info").status_code == 200
    c.post("/api/logout")
    assert c.get("/api/info").status_code == 401


def test_lockout_after_5_wrong(client):
    local(client).post("/api/pin", json={"pin": "4321"})
    c = remote(client)
    for _ in range(5):
        c.post("/api/login", json={"pin": "0000"})
    r = c.post("/api/login", json={"pin": "4321"})
    assert r.status_code == 401 and "Too many" in r.json()["detail"]

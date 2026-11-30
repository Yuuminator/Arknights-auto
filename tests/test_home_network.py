"""trust_home_network: devices on your own Wi-Fi get in without a PIN; nothing else does."""
import pytest

from server import auth


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    f = tmp_path / "server.toml"
    monkeypatch.setattr(auth, "CONFIG", f)
    return f


@pytest.mark.parametrize("ip,ok", [
    ("192.168.100.42", True), ("10.0.0.5", True), ("172.20.1.1", True), ("::ffff:192.168.1.9", True),
    ("100.101.102.103", False),      # Tailscale / VPN
    ("8.8.8.8", False),              # the internet
    ("", False), ("garbage", False),
])
def test_home_network_addresses(cfg, ip, ok):
    cfg.write_text('[server]\nhost = "0.0.0.0"\nport = 8000\ntrust_home_network = true\n')
    assert auth.is_home_network(ip, {}) is ok


def test_off_by_default_and_never_through_a_proxy(cfg):
    cfg.write_text('[server]\nhost = "0.0.0.0"\nport = 8000\n')
    assert not auth.is_home_network("192.168.1.9", {})
    cfg.write_text('[server]\nport = 8000\ntrust_home_network = true\n')
    assert not auth.is_home_network("192.168.1.9", {"x-forwarded-for": "1.2.3.4"})


def test_setting_a_pin_keeps_the_setting(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "SESSIONS", tmp_path / "sessions.json")
    cfg.write_text('[server]\nhost = "0.0.0.0"\nport = 8000\ntrust_home_network = true\n')
    auth.set_pin("1234")
    assert auth.server_settings()["trust_home_network"] and auth.pin_is_set()

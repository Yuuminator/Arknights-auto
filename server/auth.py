"""[ADD-ON] PIN login for the control panel.

- Opened on this PC (http://localhost:8000): no PIN needed.
- Opened from a phone / another device: PIN required. The PIN is stored only as a
  salted PBKDF2 hash in config/server.toml (gitignored).
- Requests that arrive through a proxy (e.g. Tailscale serve forwards to localhost)
  are treated as remote, so they still need the PIN.

Set the PIN from the PC's panel, or:
    python -m server.auth set-pin 1234
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
import time
import pathlib
import ipaddress
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "server.toml"
SESSIONS = ROOT / "data" / "sessions.json"
SESSION_DAYS = 30
COOKIE = "ak_session"

_fails: dict[str, list[float]] = {}


def _load() -> dict:
    if CONFIG.exists():
        # utf-8-sig: accept files saved with a BOM (e.g. by Notepad / PowerShell 5)
        return tomllib.loads(pathlib.Path(CONFIG).read_text(encoding="utf-8-sig"))
    return {}


def server_settings() -> dict:
    cfg = _load().get("server", {})
    return {"host": cfg.get("host", "0.0.0.0"), "port": int(cfg.get("port", 8000)),
            "trust_home_network": bool(cfg.get("trust_home_network", False))}


def pin_is_set() -> bool:
    return bool(_load().get("auth", {}).get("pin_hash"))


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 200_000).hex()


def set_pin(pin: str) -> None:
    if not (pin.isdigit() and 4 <= len(pin) <= 12):
        raise ValueError("PIN must be 4-12 digits.")
    salt = secrets.token_bytes(16)
    s = server_settings()
    CONFIG.write_text(
        "# Control panel settings (not committed).\n"
        f"[server]\nhost = \"{s['host']}\"\nport = {s['port']}\n"
        f"trust_home_network = {'true' if s['trust_home_network'] else 'false'}\n\n"
        f"[auth]\npin_salt = \"{salt.hex()}\"\npin_hash = \"{_hash(pin, salt)}\"\n",
        encoding="utf-8")
    # A new PIN logs out every phone
    SESSIONS.unlink(missing_ok=True)


def check_pin(pin: str, client: str) -> tuple[bool, str]:
    now = time.time()
    recent = [t for t in _fails.get(client, []) if now - t < 300]
    if len(recent) >= 5:
        return False, "Too many wrong PINs. Wait 5 minutes."
    a = _load().get("auth", {})
    if not a.get("pin_hash"):
        return False, "No PIN set yet. Open the panel on the PC to set one."
    ok = hmac.compare_digest(_hash(pin, bytes.fromhex(a["pin_salt"])), a["pin_hash"])
    if not ok:
        recent.append(now)
        _fails[client] = recent
        return False, "Wrong PIN."
    _fails.pop(client, None)
    return True, ""


def _sessions() -> dict:
    try:
        return json.loads(SESSIONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def new_session() -> str:
    tok = secrets.token_urlsafe(32)
    s = {k: v for k, v in _sessions().items() if v > time.time()}
    s[hashlib.sha256(tok.encode()).hexdigest()] = time.time() + SESSION_DAYS * 86400
    SESSIONS.parent.mkdir(parents=True, exist_ok=True)
    SESSIONS.write_text(json.dumps(s), encoding="utf-8")
    return tok


def valid_session(tok: str | None) -> bool:
    if not tok:
        return False
    exp = _sessions().get(hashlib.sha256(tok.encode()).hexdigest())
    return bool(exp and exp > time.time())


def end_session(tok: str | None) -> None:
    if not tok:
        return
    s = _sessions()
    s.pop(hashlib.sha256(tok.encode()).hexdigest(), None)
    SESSIONS.write_text(json.dumps(s), encoding="utf-8")


def is_local(client_host: str | None, headers) -> bool:
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        return False
    proxied = any(h in headers for h in ("x-forwarded-for", "tailscale-user-login", "forwarded"))
    return not proxied


def is_home_network(client_host: str | None, headers) -> bool:
    """trust_home_network = true in config/server.toml: devices on your own network (e.g. your
    laptop on the same Wi-Fi) get in without a PIN. Only private addresses (192.168.x, 10.x,
    172.16-31.x) count - never the internet, a VPN like Tailscale (100.x), or a proxy."""
    if not server_settings()["trust_home_network"]:
        return False
    try:
        ip = ipaddress.ip_address((client_host or "").split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    lan = ip.is_private and not ip.is_loopback and ip not in ipaddress.ip_network("100.64.0.0/10")
    proxied = any(h in headers for h in ("x-forwarded-for", "tailscale-user-login", "forwarded"))
    return lan and not proxied


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "set-pin":
        set_pin(sys.argv[2])
        print("PIN saved. Phones will need to log in again.")
    else:
        print("usage: python -m server.auth set-pin <4-12 digits>")

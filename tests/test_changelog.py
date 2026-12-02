"""CHANGELOG.json feeds the "What's new" window after an update."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

import server.app as appmod
from server import updater

ROOT = Path(__file__).resolve().parents[1]


def test_every_version_has_notes():
    # a release (or the testing build of it) must say what's new - add it to CHANGELOG.json
    versions = json.loads((ROOT / "CHANGELOG.json").read_text(encoding="utf-8"))
    release = updater.current_version().split("-")[0]
    entry = next((v for v in versions if v["version"] == release), None)
    assert entry and entry["items"], f"add notes for {release} to CHANGELOG.json"
    keys = [updater._vtuple(v["version"]) for v in versions]
    assert keys == sorted(keys, reverse=True), "CHANGELOG.json must be newest first"


def test_changelog_endpoint():
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    r = c.get("/api/changelog").json()
    assert r["versions"][0]["items"]

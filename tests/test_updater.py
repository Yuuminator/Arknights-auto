"""Update button: version check, which files an update may replace, ZIP install. No network."""
import io
import json
import zipfile
from pathlib import Path

import pytest

from server import updater


@pytest.fixture()
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "ROOT", tmp_path)
    monkeypatch.setattr(updater, "VERSION_FILE", tmp_path / "VERSION")
    monkeypatch.setattr(updater, "UPDATE_FILE", tmp_path / "data" / "update.json")
    monkeypatch.setattr(updater, "restart_soon", lambda *a, **k: None)
    monkeypatch.setattr(updater, "_refresh_packages", lambda: None)
    (tmp_path / "VERSION").write_text("2.0.0\n")
    return tmp_path


def test_repo_setting(root):
    assert updater.repo() is None
    updater.set_repo("https://github.com/someone/ak-daily.git")
    assert updater.repo() == "someone/ak-daily"
    with pytest.raises(ValueError):
        updater.set_repo("not a repo")


def test_check_compares_versions(root, monkeypatch):
    updater.set_repo("someone/ak-daily")
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: b"2.1.0\n")
    r = updater.check()
    assert r["available"] is True and r["latest"] == "2.1.0" and r["branch"] == "main"
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: b"2.0.0")
    assert updater.check()["available"] is False
    assert updater._vtuple("2.10.0") > updater._vtuple("2.9.9")


def test_check_without_repo_says_what_to_do(root):
    r = updater.check()
    assert r["available"] is False and "Settings" in r["message"]


def test_keep_rules():
    keep = updater._keep
    assert keep(Path("config/server.toml")) and keep(Path("config/maa/profiles/default.toml"))
    assert not keep(Path("config/server.example.toml"))
    assert keep(Path("data/plan.json")) and keep(Path("logs/x.log")) and keep(Path("tools/maa/maa.exe"))
    assert keep(Path(".venv/x")) and keep(Path("app/node_modules/x/y.js"))
    assert not keep(Path("server/app.py")) and not keep(Path("server/web/index.html"))


def test_zip_update_replaces_code_and_keeps_personal_files(root, monkeypatch):
    (root / "server").mkdir()
    (root / "server" / "app.py").write_text("old")
    (root / "config").mkdir()
    (root / "config" / "server.toml").write_text("mine")
    (root / "data").mkdir()
    (root / "data" / "plan.json").write_text("my plan")
    (root / "server" / "web" / "assets").mkdir(parents=True)
    (root / "server" / "web" / "assets" / "index-OLD.js").write_text("old build")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ak-daily-main/VERSION", "2.1.0\n")
        z.writestr("ak-daily-main/server/web/assets/index-NEW.js", "new build")
        z.writestr("ak-daily-main/server/app.py", "new")
        z.writestr("ak-daily-main/config/server.toml", "theirs")
        z.writestr("ak-daily-main/config/server.example.toml", "template")
        z.writestr("ak-daily-main/data/plan.json", "their plan")
    zipped = buf.getvalue()
    updater.set_repo("someone/ak-daily")
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: zipped if "codeload" in url else b"2.1.0")
    r = updater.apply()
    assert r["updated"] and r["version"] == "2.1.0"
    assert (root / "server" / "app.py").read_text() == "new"
    assert (root / "config" / "server.example.toml").read_text() == "template"
    assert (root / "config" / "server.toml").read_text() == "mine"          # kept
    assert (root / "data" / "plan.json").read_text() == "my plan"           # kept
    assert updater.current_version() == "2.1.0"
    assert [p.name for p in (root / "server" / "web" / "assets").iterdir()] == ["index-NEW.js"]   # old build gone


def test_zip_with_bad_paths_is_refused(root, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x/../../evil.txt", "no")
    updater.set_repo("someone/ak-daily")
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: buf.getvalue() if "codeload" in url else b"9.0.0")
    with pytest.raises(RuntimeError):
        updater.apply()
    assert not (root.parent / "evil.txt").exists()


def test_setup_file_install_knows_the_repo(root):
    # installed with the setup file: no git clone, no Settings entry, but UPDATE_REPO in the folder
    (root / "UPDATE_REPO").write_text("Yuuminator/Arknights-auto")
    assert updater.repo() == "Yuuminator/Arknights-auto"
    updater.set_repo("someone/fork")            # a repo set in Settings still wins
    assert updater.repo() == "someone/fork"


def test_versions_know_testing_builds():
    v = updater._vtuple
    assert v("2.4.0-dev.3") < v("2.4.0") < v("2.4.1-dev.1")
    assert v("2.3.5") < v("2.4.0-dev.1") and v("2.4.0-dev.2") < v("2.4.0-dev.10")


def test_channels_pick_the_branch_and_switching_is_offered(root, monkeypatch):
    updater.set_repo("someone/ak-daily")
    seen = []
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: seen.append(url) or b"2.4.0-dev.1")
    assert updater.channel() == "stable"
    updater.set_channel("testing")
    assert updater.repo() == "someone/ak-daily"                     # the channel doesn't drop the repo
    r = updater.check()
    assert "/dev/VERSION" in seen[-1] and r["switching"] and r["available"] and "Testing" in r["message"]
    # back to stable while on dev: offered even though 2.3.5 < 2.4.0-dev.1
    updater._save_cfg(branch="dev")
    updater.set_channel("stable")
    monkeypatch.setattr(updater, "_get", lambda url, timeout=20: b"2.3.5")
    r = updater.check()
    assert r["branch"] == "main" and r["switching"] and r["available"]
    with pytest.raises(ValueError):
        updater.set_channel("nightly")

"""The panel restarts itself when its code changes (git pull, setup file, Update button),
but only once no job is running."""
from server import updater


def test_restarts_after_an_outside_update_once_idle(monkeypatch):
    stamps = iter(["2.4.1-dev.7@aaa", "2.4.1-dev.7@aaa", "2.4.1-dev.8@bbb", "2.4.1-dev.8@bbb", "2.4.1-dev.8@bbb"])
    monkeypatch.setattr(updater, "code_stamp", lambda: next(stamps))
    monkeypatch.setattr(updater, "current_version", lambda: "2.4.1-dev.8")
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)
    restarts, said = [], []
    monkeypatch.setattr(updater, "restart_soon", lambda *a, **k: restarts.append(a))
    busy = iter([True, False])                 # a job is running at first
    t = updater.watch_for_updates(lambda: next(busy), said.append, every=0)
    t.join(5)
    assert not t.is_alive() and len(restarts) == 1
    assert "restarts when the current job is done" in said[0] and "Restarting" in said[-1]
    assert updater.STARTED_STAMP == "2.4.1-dev.7@aaa"


def test_code_stamp_has_version_and_commit():
    s = updater.code_stamp()
    assert s.startswith(updater.current_version())


def test_waits_until_the_files_stop_changing(monkeypatch):
    # VERSION changes first, the commit a moment later: restart once, after both
    stamps = iter(["v9@a", "v10@a", "v10@b", "v10@b"])
    monkeypatch.setattr(updater, "code_stamp", lambda: next(stamps))
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)
    seen = []
    monkeypatch.setattr(updater, "restart_soon", lambda *a, **k: seen.append("restart"))
    t = updater.watch_for_updates(lambda: False, lambda text: None, every=0)
    t.join(5)
    assert seen == ["restart"]

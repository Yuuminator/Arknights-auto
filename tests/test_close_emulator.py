"""After automatic jobs (auto-farm, base auto-rotate) MuMu is closed - once nothing else is queued."""
from types import SimpleNamespace

from server import settings
from server.maa import runner as rm
from tests.test_freeze import _runner


def _setup(monkeypatch):
    r = _runner()
    r.current = None
    closed = []
    monkeypatch.setattr(rm, "get_emulator", lambda: SimpleNamespace(shutdown=lambda log: closed.append(1)))
    return r, closed


def test_closes_after_an_automatic_job(monkeypatch):
    r, closed = _setup(monkeypatch)
    r._maybe_close_emulator(rm.Job(1, "base", "Base: shift 0", [], "auto"))
    assert closed == [1]


def test_not_after_a_job_you_started(monkeypatch):
    r, closed = _setup(monkeypatch)
    r._maybe_close_emulator(rm.Job(1, "farm", "Farm 1-7", [], "panel"))
    assert closed == []


def test_not_while_something_else_is_queued(monkeypatch):
    r, closed = _setup(monkeypatch)
    r.queue.append(rm.Job(2, "base", "Base: shift 0 (retry)", [], "auto"))
    r._maybe_close_emulator(rm.Job(1, "base", "Base: shift 0", [], "auto"))
    assert closed == []


def test_not_after_stop_or_when_turned_off(monkeypatch):
    r, closed = _setup(monkeypatch)
    r._stop_requested = True
    r._maybe_close_emulator(rm.Job(1, "base", "Base", [], "auto"))
    r._stop_requested = False
    settings.update(close_emulator_after_auto=False)
    r._maybe_close_emulator(rm.Job(1, "base", "Base", [], "auto"))
    assert closed == []

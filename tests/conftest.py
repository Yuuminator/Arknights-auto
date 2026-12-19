"""Shared test setup: tests never write to the real logs/panel.log or data/progress.json."""
import pytest

from server import autofarm, progress, settings
from server.maa import core_update
from server.maa import runner as runner_mod


@pytest.fixture(autouse=True)
def _no_real_panel_log(tmp_path, monkeypatch):
    monkeypatch.setattr(runner_mod, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(progress, "FILE", tmp_path / "progress.json")
    monkeypatch.setattr(runner_mod, "HISTORY_FILE", tmp_path / "jobs.json")
    monkeypatch.setattr(runner_mod, "RECRUIT_FILE", tmp_path / "recruit.json")
    monkeypatch.setattr(core_update, "FILE", tmp_path / "maa-update.json")
    monkeypatch.setattr(autofarm, "FILE", tmp_path / "autofarm.json")
    monkeypatch.setattr(settings, "FILE", tmp_path / "settings.json")

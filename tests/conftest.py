"""Shared test setup: tests never write to the real logs/panel.log."""
import pytest

from server.maa import runner as runner_mod


@pytest.fixture(autouse=True)
def _no_real_panel_log(tmp_path, monkeypatch):
    monkeypatch.setattr(runner_mod, "LOG_DIR", tmp_path / "logs")

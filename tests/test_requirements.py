"""Every package the app imports must be in requirements.txt - a missing one (Pillow in 2.3.0)
crashed the panel on other PCs after an update, while it worked here."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIP_NAME = {"PIL": "pillow", "yaml": "pyyaml"}      # import name -> package name where they differ


def test_every_third_party_import_is_a_requirement():
    reqs = {re.split(r"[<>=\[ ;#]", line.strip())[0].lower()
            for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")}
    own = {"server", "addons", "tests"}
    missing = set()
    for f in list((ROOT / "server").rglob("*.py")) + list((ROOT / "addons").rglob("*.py")):
        for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", f.read_text(encoding="utf-8"), re.M):
            mod = m.group(1)
            if mod in own or mod in sys.stdlib_module_names or mod == "__future__":
                continue
            if PIP_NAME.get(mod, mod).lower() not in reqs:
                missing.add(f"{mod} ({f.relative_to(ROOT)})")
    assert not missing, f"add to requirements.txt: {sorted(missing)}"


def test_nothing_missing_here():
    from server import updater
    assert updater.missing_packages() == []


def test_a_crash_says_why_and_goes_to_the_log(monkeypatch):
    from fastapi.testclient import TestClient
    import server.app as appmod
    said = []
    monkeypatch.setattr(appmod.runner, "_say", lambda text, level="INFO", source="ADD-ON": said.append((level, text)))
    monkeypatch.setattr(appmod.autofarm, "public", lambda: (_ for _ in ()).throw(ImportError("No module named 'PIL'")))
    c = TestClient(appmod.app, client=("127.0.0.1", 1), raise_server_exceptions=False)
    r = c.get("/api/autofarm")
    assert r.status_code == 500 and "No module named 'PIL'" in r.json()["detail"]
    assert said and said[-1][0] == "ERROR" and "/api/autofarm" in said[-1][1]

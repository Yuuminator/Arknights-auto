"""Create formations: which rooms/shifts get made, what MAA is told, and the switch gate."""
import json

from PIL import Image, ImageDraw

from addons.base import formation_maker as fmk
from addons.base import plan as bp
from tests.test_formations import plan3 as _plan3


def test_only_formation_rooms_with_people(tmp_path, monkeypatch):
    p = _plan3()
    todo = fmk.rooms_to_make(p)
    types = {t["room"]["type"] for t in todo}
    assert types <= fmk.TAPPER_TYPES
    assert all(not t["room"]["skip"] for t in todo)
    assert all(len(t["shifts"]) == min(3, len(p["shifts"])) for t in todo)


def test_a_room_needs_redoing_when_its_operators_change():
    p = _plan3()
    first = fmk.rooms_to_make(p)[0]
    p["formations_made"] = {x["room"]["id"]: fmk.room_sig(x) for x in fmk.rooms_to_make(p)}
    assert fmk.missing(p) == []
    room = first["room"]["id"]
    p["cells"][room][0] = ["char_002_amiya"] + p["cells"][room][0][1:]
    assert [x["room"]["id"] for x in fmk.missing(p)] == [room]


def test_maa_is_told_it_is_the_control_center(tmp_path, monkeypatch):
    monkeypatch.setattr(fmk, "PLAN_FILE", tmp_path / "plan.json")
    names = fmk.write_pick(["char_2015_dusk", "char_2024_chyue"])
    d = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    assert list(d["plans"][0]["rooms"]) == ["control"]
    room = d["plans"][0]["rooms"]["control"][0]
    assert room["operators"] == names and room["autofill"] is False
    assert "Fiammetta" not in d["plans"][0] and "drones" not in d["plans"][0]   # never touch those


def test_maa_config_only_skips_walking(tmp_path, monkeypatch):
    monkeypatch.setattr(fmk, "CFG", tmp_path / "cfg")
    monkeypatch.setattr(fmk, "PLAN_FILE", tmp_path / "cfg" / "plan.json")
    prof = tmp_path / "default.toml"
    prof.write_text("[connection]\n")
    fmk.prepare_maa_config(prof)
    task = json.loads((tmp_path / "cfg" / "tasks" / f"{fmk.TASK_NAME}.json").read_text())["tasks"][0]
    assert task["params"]["facility"] == ["Control"] and task["params"]["drones"] == "_NotUse"
    over = json.loads((tmp_path / "cfg" / "resource" / "tasks" / "tasks.json").read_text())
    assert set(over) == {"InfrastBegin", "InfrastControl", "InfrastControlMini", "InfrastEnterFacility",
                         "InfrastEnterOperList"}


def test_knows_the_picker_also_without_deselect_all():
    im = Image.new("RGB", (1920, 1080), (240, 240, 240))
    assert not fmk._on_picker(im)
    im.putpixel(fmk.P_PICKER_CONFIRM, (0, 117, 169))
    im.putpixel(fmk.P_PICKER_TITLE, (204, 204, 204))
    assert fmk._on_picker(im)


def test_finds_delete_buttons():
    im = Image.new("RGB", (1920, 1080), (60, 60, 60))
    d = ImageDraw.Draw(im)
    for y in (686, 912):
        d.rectangle((420, y - 15, 476, y + 15), fill=(162, 86, 86))
    ys = fmk._trash_buttons(im)
    assert len(ys) == 2 and abs(ys[0] - 686) < 6 and abs(ys[1] - 912) < 6


def test_switch_needs_formations_made(monkeypatch, tmp_path):
    monkeypatch.setattr(bp, "FILE", tmp_path / "plan.json")
    monkeypatch.setattr(bp, "MAA_FILE", tmp_path / "rot.json")
    from fastapi.testclient import TestClient
    import server.app as appmod
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    p = _plan3()
    p["formations"] = False
    c.put("/api/base/plan", json={"plan": p})
    r = c.post("/api/base/formations", json={"formations": True})
    assert r.status_code == 400 and "Create formations" in r.json()["detail"]
    for x in fmk.rooms_to_make(bp.load()):
        bp.mark_room_made(x["room"]["id"], fmk.room_sig(x))
    assert c.post("/api/base/formations", json={"formations": True}).status_code == 200

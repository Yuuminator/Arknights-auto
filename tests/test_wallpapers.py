"""Official wallpapers: only from Yostar's image server, saved per PC, title/artist kept."""
import io

import pytest
from PIL import Image

from server import wallpapers as wp


@pytest.fixture()
def tmp_walls(tmp_path, monkeypatch):
    monkeypatch.setattr(wp, "DIR", tmp_path / "w")
    monkeypatch.setattr(wp, "META", tmp_path / "w" / "wallpapers.json")
    return tmp_path


def png(w, h):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (20, 40, 60)).save(b, "PNG")
    return b.getvalue()


def test_only_yostar_images(tmp_walls):
    with pytest.raises(ValueError):
        wp.download(1, "https://evil.example.com/a.png")
    with pytest.raises(ValueError):
        wp.download(1, "http://webusstatic.yo-star.com/a.png")     # https only


def test_download_resizes_and_keeps_credit(tmp_walls, monkeypatch):
    monkeypatch.setattr(wp, "_get", lambda url, timeout=30: png(3840, 2160))
    w = wp.download(5222, "https://webusstatic.yo-star.com/x.png", "2026 Thanksgiving", "Maeka")
    assert w["url"] == "/mywallpapers/fankit-5222.webp" and w["author"] == "Maeka"
    assert w["w"] == wp.MAX_W and not w["tall"]
    assert [x["id"] for x in wp.local()] == [5222]
    assert wp.remove(5222) and wp.local() == []


def test_tall_pictures_are_flagged(tmp_walls, monkeypatch):
    monkeypatch.setattr(wp, "_get", lambda url, timeout=30: png(1080, 1920))
    assert wp.download(7, "https://webusstatic.yo-star.com/t.png")["tall"]


def test_fankit_list_drops_foreign_images(monkeypatch):
    import json
    rows = [{"id": 1, "title": "a", "author": "x", "image1": "https://webusstatic.yo-star.com/1.png", "smallImage": "s"},
            {"id": 2, "title": "b", "author": "y", "image1": "https://other.example/2.png", "smallImage": "s"}]
    monkeypatch.setattr(wp, "_cache", {})
    monkeypatch.setattr(wp, "_get", lambda url, timeout=30: json.dumps({"code": 0, "data": {"count": 2, "rows": rows}}).encode())
    d = wp.fankit(1, 12)
    assert [r["id"] for r in d["rows"]] == [1] and d["count"] == 2

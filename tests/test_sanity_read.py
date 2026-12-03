"""Sanity from the main menu: parse what Windows' OCR reads, and only for jobs that don't farm."""
from server import sanity_read as sr
from server.maa import runner as rm


def test_parse_main_menu_text():
    assert sr.parse("'115\nsanity /210") == (115, 210)          # what OCR read on the real screen
    assert sr.parse("+ 98\nSanity / 135") == (98, 135)
    assert sr.parse("4115\nSanity /210") == (115, 210)          # the "+" read as a digit
    assert sr.parse("312\nSanity /210") == (312, 210)           # over max after potions: fine
    assert sr.parse("Terminal 16-1") is None                     # not the sanity box
    assert sr.parse("Sanity") is None and sr.parse("") is None


def _segs(tasks):
    job = rm.Job(1, "x", "x", tasks)
    segs = [("maa", list(tasks))]
    return rm.Runner._with_sanity_read(job, segs)


def test_read_after_the_game_opens_only_when_not_farming():
    base = [{"type": "StartUp"}, {"type": "Infrast"}, {"type": "Custom"}]
    assert [k for k, _ in _segs(base)] == ["maa", "sanity", "maa"]
    farm = [{"type": "StartUp"}, {"type": "Fight"}, {"type": "Award"}]
    assert [k for k, _ in _segs(farm)] == ["maa"]                # MAA reports sanity while farming
    only = [{"type": "StartUp"}]
    assert [k for k, _ in _segs(only)] == ["maa", "sanity"]      # "Open game" reads it too

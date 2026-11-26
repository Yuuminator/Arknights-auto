import pytest

from server.commands import normalize_stage, parse


@pytest.mark.parametrize("text,kind,stage,times", [
    ("farm 1-7", "farm", "1-7", None),
    ("Farm 1-7 for me", "farm", "1-7", None),
    ("ayo jarvis, farm 1-7 for me", "farm", "1-7", None),
    ("Hey Jarvis farm one seven three times", "farm", "1-7", 3),
    ("jarvis farm one dash seven five times", "farm", "1-7", 5),
    ("farm 1-7 x6", "farm", "1-7", 6),
    ("farm 1-7 6x", "farm", "1-7", 6),
    ("farm CE-6", "farm", "CE-6", None),
    ("farm ce6 twice", "farm", "CE-6", 2),
    ("farm see e six", "farm", "CE-6", None),
    ("run LS 6 10 times", "farm", "LS-6", 10),
    ("farm SK-5 until out of sanity", "farm", "SK-5", None),
    ("farm TD-8", "farm", "TD-8", None),
    ("farm td 8 twenty times", "farm", "TD-8", 20),
    ("farm 10-6", "farm", "10-6", None),
    ("farm H8-4", "farm", "H8-4", None),
    ("farm last stage", "farm", "", None),
    ("do my dailies", "daily", "", None),
    ("Jarvis, run the daily routine", "daily", "", None),
    ("collect rewards", "rewards", "", None),
    ("stop", "stop", "", None),
    ("jarvis cancel that", "stop", "", None),
    ("what are you doing", "status", "", None),
    ("how much sanity do I have", "status", "", None),
    ("open the game", "startup", "", None),
    ("sing me a song", "unknown", "", None),
    # what Whisper actually heard for "farm 1-7 one time"
    ("Finish 1-7 one time.", "farm", "1-7", 1),
    ("Firm CE-6 three times", "farm", "CE-6", 3),
    ("1-7 five times please", "farm", "1-7", 5),
    ("can you get me some 1-7 twice", "farm", "1-7", 2),
    ("I'd like to go outside at 7", "unknown", "", None),
    ("hey jarvis farm my plan", "plan", "", None),
    ("farm for the plan", "plan", "", None),
    ("scan my depot", "scan", "", None),
    ("jarvis update my inventory", "scan", "", None),
])
def test_parse(text, kind, stage, times):
    c = parse(text)
    assert (c.kind, c.stage, c.times) == (kind, stage, times), c


def test_event():
    c = parse("jarvis farm the event stage 3 times")
    assert c.kind == "farm" and c.event and c.times == 3


from server.commands import parse_many


def kinds(text):
    return [(c.kind, c.stage, c.times) for c in parse_many(text)]


@pytest.mark.parametrize("text,want", [
    # every job opens the game anyway, so "open the game" is dropped when a job follows
    ("hey jarvis open the game and farm 1-7", [("farm", "1-7", None)]),
    ("ayo jarvis, open the game then farm one seven three times", [("farm", "1-7", 3)]),
    ("farm 1-7 three times, then collect rewards and close the game",
     [("farm", "1-7", 3), ("rewards", "", None), ("close", "", None)]),
    ("farm CE-6 twice and then farm LS-6 x3", [("farm", "CE-6", 2), ("farm", "LS-6", 3)]),
    ("stop and farm 1-7", [("stop", "", None), ("farm", "1-7", None)]),
    ("do my dailies, after that farm the event stage", [("daily", "", None), ("farm", "", None)]),
    # "and" inside one command must not create duplicates
    ("collect the credit store and friends", [("rewards", "", None)]),
    # filler is ignored; a single command still works
    ("farm 1-7 please and thanks", [("farm", "1-7", None)]),
    ("open the game", [("startup", "", None)]),
    ("sing me a song", [("unknown", "", None)]),
])
def test_chains(text, want):
    assert kinds(text) == want


@pytest.mark.parametrize("raw,code", [
    ("1 7", "1-7"), ("one seven", "1-7"), ("ce 6", "CE-6"), ("pr-a 2", "PR-A-2"),
])
def test_normalize(raw, code):
    assert normalize_stage(raw) == code

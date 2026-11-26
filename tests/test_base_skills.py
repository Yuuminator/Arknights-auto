from addons.base.skills import operator_tags, rich, skills_for


def test_tags_rooms_and_effects():
    t = operator_tags({"char_4228_closur": {"elite": 0, "level": 1}})
    fia = t["char_300_phenxi"]
    assert fia["rooms"] == ["dormitory"] and "morale" in fia["effects"]       # the smiley one
    clo = t["char_4228_closur"]
    assert {"control", "trading"} <= set(clo["rooms"]) and "orders" in clo["effects"]
    # at E0 Closure doesn't have her Trading Post skill yet
    assert "trading" not in clo["rooms_now"] and "control" in clo["rooms_now"]
    assert t["char_300_phenxi"]["rooms_now"] == []                            # not in the fake scan


def test_rich_text_colours_and_is_safe():
    assert rich("Morale <@cc.vup>+2</> per hour") == 'Morale <span class="up">+2</span> per hour'
    # glossary links keep only their text; nested styles close properly
    assert rich("<$cc.tra.closure><@cc.kw>Special Order</></> ok") == '<span class="kw">Special Order</span> ok'
    # anything that isn't game markup is escaped
    assert "<script>" not in rich("<script>alert(1)</script>")


def test_fiammetta_dorm_skills():
    s = skills_for("char_300_phenxi")
    names = [o["name"] for slot in s for o in slot["options"]]
    assert "Self-Discipline" in names and "Communal Suffering" in names
    assert all(o["room"] == "Dormitory" for slot in s for o in slot["options"])


def test_active_version_follows_elite():
    # Closure's Trading Post skill unlocks at E2
    e0 = skills_for("char_4228_closur", {"elite": 0, "level": 1})
    e2 = skills_for("char_4228_closur", {"elite": 2, "level": 1})
    tp = lambda s: next(o for slot in s for o in slot["options"] if o["room"] == "Trading Post")
    assert tp(e0)["active"] is False and tp(e2)["active"] is True and tp(e2)["unlock"] == "E2"

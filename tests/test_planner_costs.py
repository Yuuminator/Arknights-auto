"""Planner cost math against values checked in the game data (Global)."""
import pytest

from addons.planner.costs import EXP, LMD, State, find_operator, summary, upgrade_cost
from addons.planner.data import load


def test_find_operator():
    res = find_operator("texas")
    assert res[0]["id"] == "char_102_texas"
    assert res[0]["stars"] == 5
    assert find_operator("zzzz") == []


def test_texas_e2_promotion_only():
    # 5-star E2: 120,000 LMD + Texas's own E2 materials (from character_table)
    c = upgrade_cost("char_102_texas", State(elite=1, level=70), State(elite=2, level=1))
    assert c[LMD] == 120_000
    assert c["3213"] == 3 and c["30034"] == 8 and c["30013"] == 16
    assert EXP not in c


def test_levels_add_exp_and_lmd():
    c = upgrade_cost("char_102_texas", State(elite=0, level=1), State(elite=0, level=50))
    g = load("gamedata_const")
    assert c[EXP] == sum(g["characterExpMap"][0][:49])
    assert c[LMD] == sum(g["characterUpgradeCostMap"][0][:49])


def test_skill_levels_and_masteries():
    t = load("character_table")["char_102_texas"]
    c = upgrade_cost("char_102_texas", State(elite=2, level=1, skill_level=1),
                     State(elite=2, level=1, skill_level=7, masteries=[0, 3, 0]))
    want = {}
    for lv in t["allSkillLvlup"]:
        for x in lv["lvlUpCost"]:
            want[x["id"]] = want.get(x["id"], 0) + x["count"]
    for m in t["skills"][1]["levelUpCostCond"]:
        for x in m["levelUpCost"]:
            want[x["id"]] = want.get(x["id"], 0) + x["count"]
    assert dict(c) == want


def test_nothing_to_do():
    s = State(elite=2, level=80, skill_level=7, masteries=[3, 3, 0])
    assert upgrade_cost("char_102_texas", s, s) == {}


def test_summary_has_modules_for_six_star():
    s = summary("char_003_kalts")
    assert s["stars"] == 6 and s["max_elite"] == 2 and len(s["skills"]) == 3

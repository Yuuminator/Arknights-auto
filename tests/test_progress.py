"""Daily done today? Annihilation runs this week? (Global resets: 04:00 UTC-7, week on Monday.)"""
import calendar

from server import progress as pg
from server.maa import tasks as tb
from tests.test_freeze import _runner, feed
from server.maa import runner as rm


def utc(y, mo, d, h, mi=0):
    return calendar.timegm((y, mo, d, h, mi, 0))


def test_reset_times():
    # 2026-11-30 is a Monday. 04:00 UTC-7 = 11:00 UTC
    assert pg.day_start(utc(2026, 11, 30, 10, 59)) == utc(2026, 11, 29, 11)
    assert pg.day_start(utc(2026, 11, 30, 11, 0)) == utc(2026, 11, 30, 11)
    assert pg.week_start(utc(2026, 12, 3, 20)) == utc(2026, 11, 30, 11)      # Thursday -> Monday
    assert pg.week_start(utc(2026, 11, 30, 10)) == utc(2026, 11, 23, 11)     # Monday before reset


def test_daily_done_until_the_next_reset():
    t = utc(2026, 11, 30, 14)
    assert not pg.summary(t)["daily"]["done"]
    pg.record_daily(t)
    assert pg.summary(t + 3600)["daily"]["done"]
    assert not pg.summary(utc(2026, 12, 1, 11, 1))["daily"]["done"]         # next day after reset


def test_claiming_rewards_counts_as_daily_done():
    t = utc(2026, 11, 30, 14)
    pg.record_rewards(t)
    s = pg.summary(t)["daily"]
    assert s["done"] and s["rewards_at"] == t and s["daily_at"] is None


def test_annihilation_runs_this_week():
    mon = utc(2026, 11, 30, 12)
    pg.record_annihilation(3, mon)
    a = pg.summary(mon)["annihilation"]
    assert (a["runs"], a["max"], a["left"], a["orundum"]) == (3, 5, 2, 1200)
    pg.record_annihilation(3, mon + 60)
    a = pg.summary(mon + 120)["annihilation"]
    assert a["left"] == 0 and a["orundum"] == 1800
    assert pg.summary(utc(2026, 12, 7, 11, 1))["annihilation"]["runs"] == 0  # next Monday


def test_runner_counts_annihilation_rewards_and_daily():
    _, tasks = tb.farm_with_extras("1-7", 2, 0, ["annihilation", "award"], anni_times=3)
    job = rm.Job(1, "farm", "Farm", tasks)
    r = _runner()
    feed(r, job, "StartUp Start", "StartUp Completed",
         "Fight Start", "Mission started (1 times, use 25 sanity)", "Mission started (1 times, use 25 sanity)",
         "Fight Completed",
         "Fight Start", "Mission started (2 times, use 12 sanity)", "Fight Completed")    # 1-7: not annihilation
    s = pg.summary()
    assert s["annihilation"]["runs"] == 2 and not s["daily"]["done"]
    feed(r, job, "Award Start", "Award Completed")
    assert pg.summary()["daily"]["done"]

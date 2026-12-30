from datetime import datetime, timedelta
import json

import pytest
from fastapi import HTTPException

import roads
import sleep
import store


@pytest.fixture
def pair():
    w = store.new_world("world", "Harbour")["world"]
    w.update(timezone="UTC", speed=0, model_waking=True, clock_world="2027-01-03T08:00:00+00:00")
    roads.init(w)
    p = store.character("Mira", "")
    sleep.init(w, p)
    return w, p


def step(pair, hours):
    w, p = pair
    w["clock_world"] = (roads.world_now(w) + timedelta(hours=hours)).isoformat()
    sleep.advance(w, p)


def test_profile_limits(pair):
    _, p = pair
    assert sleep.profile(p) == dict(kind="flexible", awake_hours=20, sleep_hours=8, preference="")
    p["rhythm"] = dict(kind="morning", preference=" I like dawn ", sleep_hours=7.5)
    assert sleep.profile(p)["preference"] == "I like dawn"
    for bad in (None, [], {"kind": "other"}, {"preference": "z"*301},
                {"awake_hours": True}, {"sleep_hours": "8"}, {"awake_hours": 240.5},
                {"sleep_hours": 1.25}, {"awake_hours": 0}, {"sleep_hours": float("nan")}):
        p["rhythm"] = bad
        with pytest.raises(HTTPException):
            sleep.profile(p)


def test_extended_cycle_checks_survive_restart_and_rest(pair):
    w, p = pair
    p["rhythm"] = dict(kind="cycle", awake_hours=72, sleep_hours=16)
    step(pair, 36)
    assert p["condition"]["fatigue"] == pytest.approx(50)
    assert not sleep.can_sleep(w, p)
    with pytest.raises(HTTPException):
        sleep.begin(w, p, "sleep")
    started = p["condition"]["awake_since"]
    sleep.begin(w, p, "rest")
    step(pair, .5)
    assert p["condition"]["fatigue"] == pytest.approx(36.5 / 72 * 100)
    step(pair, .5)
    assert p["condition"]["awake_since"] == started
    step(pair, 34.5)
    assert p["condition"]["fatigue"] == pytest.approx(71.5 / 72 * 100)
    sleep.begin(w, p, "rest")
    step(pair, 0.5)
    assert p["condition"]["fatigue"] == 100
    assert p["condition"]["state"] == "sleeping"
    entry = p["sleep_history"][-1]
    assert entry["forced"] and entry["cause"] == "active interval ended"
    assert datetime.fromisoformat(entry["wake_at"]) - datetime.fromisoformat(entry["start"]) == timedelta(hours=16)
    step(pair, 15.5)
    assert not sleep.due(w, p)
    with pytest.raises(HTTPException):
        sleep.resolve(w, p, True, 0, "Too early")
    p = json.loads(json.dumps(p))
    step((w,p), .5)
    assert p["condition"]["state"] == "sleeping"
    assert "Intended wake time" in sleep.due(w, p)
    sleep.resolve(w, p, True, 0, "Time for work")
    assert p["condition"]["state"] == "awake"
    assert p["condition"]["fatigue"] == 0
    assert not p["reflect_due"]
    assert p["condition"]["awake_since"] == w["clock_world"]
    step((w,p), 72)
    assert p["condition"]["state"] == "sleeping"


def test_recovery_and_retry_are_distinct_from_waking(pair):
    w, p = pair
    step(pair, 5)
    p["condition"].update(retry_wake="prior", checked_meetings=["prior"])
    sleep.begin(w, p, "sleep", hours=3.5, reason="Catch the ferry")
    assert not {"retry_wake", "checked_meetings"}.intersection(p["condition"])
    entry = p["sleep_history"][-1]
    assert p["condition"]["wake_reason"] == "Catch the ferry"
    step(pair, 2)
    assert sleep.due(w, p) == ["Fully rested"]
    with pytest.raises(HTTPException):
        sleep.resolve(w, p, False, 0, "Invalid")
    assert sleep.due(w, p) == ["Fully rested"]
    sleep.resolve(w, p, False, 1, "The tide has changed")
    assert sleep.due(w, p) == []
    assert entry["wake_checks"][0]["hours"] == 1
    assert entry["wake_checks"][0]["reason"] == p["condition"]["wake_reason"]
    step(pair, 1)
    assert sleep.due(w, p) == ["Intended wake time"]
    assert entry["wake_reason"] == "Catch the ferry"
    assert p["condition"]["state"] == "sleeping"
    sleep.resolve(w, p, True, 0, "I am ready")
    assert entry["end"] == w["clock_world"]
    assert p["condition"]["state"] == "awake"
    assert not sleep.due(w, p)


def test_daylight_is_physical_and_not_a_scripted_wake(pair):
    w, p = pair
    w["daylight"] = dict(sunrise="07:00", sunset="16:00", twilight=30)
    p["rhythm"] = dict(kind="nocturnal")
    step(pair, 0)
    assert p["condition"]["state"] == "sleeping"
    step(pair, 7.5)
    assert not sleep.due(w, p)
    assert not sleep.can_rise(w, p)
    step(pair, .5)
    assert p["condition"]["state"] == "sleeping"
    assert "Sunset" in sleep.due(w, p)
    sleep.resolve(w, p, True, 0, "Night watch")
    step(pair, 15)
    assert p["condition"]["state"] == "sleeping"
    assert p["sleep_history"][-1]["cause"] == "daylight restriction"
    step(pair, 9)
    assert "Sunset" in sleep.due(w, p)


def test_day_only_and_twilight(pair):
    w, p = pair
    p["rhythm"] = dict(kind="daylight")
    step(pair, 10)
    assert p["condition"]["state"] == "sleeping"
    step(pair, 11.5)
    assert not sleep.can_rise(w, p)
    step(pair, .5)
    assert "Sunrise" in sleep.due(w, p)
    assert p["condition"]["state"] == "sleeping"


def test_wake_requests_must_be_authorized_and_do_not_decide(pair):
    w, p = pair
    w["locations"] = [dict(id="ship", parent="", vehicle="ship")]
    w["journeys"] = [dict(vehicle="ship")]
    p["location"] = "ship"
    sleep.begin(w, p, "sleep")
    assert not sleep.due(w, p)
    with pytest.raises(HTTPException):
        sleep.wake(w, p)
    p["wakeable"] = True
    sleep.wake(w, p)
    assert p["condition"]["state"] == "sleeping"
    assert sleep.due(w, p) == ["Authorized crew wake request"]
    sleep.resolve(w, p, False, 2, "Ask the mate")
    assert not sleep.due(w, p)
    step(pair, 2)
    assert sleep.due(w, p) == ["Intended wake time"]


def test_no_missed_model_decisions_are_automated(pair):
    w, p = pair
    step(pair, 500)
    assert p["condition"]["state"] == "sleeping"
    assert sleep.due(w, p)
    assert len(p["sleep_history"]) == 1
    assert p["reflect_due"]


def test_reconfigure_sleep_keeps_original_plan_and_updates_boundaries(pair):
    w, p = pair
    sleep.begin(w, p, "sleep", hours=2, reason="Catch the ferry")
    original = json.dumps(p["sleep_history"])
    step(pair, 1)
    c = p["condition"]
    allowed = sleep.can_rise(w, p)
    p["rhythm"] = dict(kind="cycle", awake_hours=72, sleep_hours=16)
    sleep.reconfigure(w, p, allowed)
    assert c["wake_at"] == "2027-01-04T00:00:00+00:00"
    assert not sleep.can_rise(w, p)
    p["rhythm"] = dict(kind="nocturnal")
    sleep.reconfigure(w, p, False)
    assert c["wake_at"] == "2027-01-03T18:00:00+00:00"
    w["daylight"] = dict(sunrise="05:00", sunset="15:30", twilight=30)
    sleep.reconfigure(w, p, False)
    assert c["wake_at"] == "2027-01-03T15:30:00+00:00"
    c["retry_wake"] = c["wake_at"]
    w["daylight"]["sunset"] = "08:30"
    sleep.reconfigure(w, p, False)
    assert c["wake_at"] == w["clock_world"]
    assert c["state"] == "sleeping"
    assert not c.get("retry_wake")
    assert "Intended wake time" in sleep.due(w, p)
    assert json.dumps(p["sleep_history"]) == original


def test_reconfigure_unrelated_edit_respects_previous_continue_choice(pair):
    w, p = pair
    sleep.begin(w, p, "sleep", hours=1)
    step(pair, 1)
    sleep.resolve(w, p, False, 6, "Late shift")
    allowed = sleep.can_rise(w, p)
    p["rhythm"] = dict(kind="evening")
    sleep.reconfigure(w, p, allowed)
    assert p["condition"]["wake_at"] == "2027-01-03T15:00:00+00:00"
    assert not sleep.due(w, p)

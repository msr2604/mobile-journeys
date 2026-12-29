"""What a command is doing, written down by the command and read by the views."""

import importlib.util
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from journey_core.book import write_json
from journey_core.workspace import CAPTURE_WALK, AppSpace

from journey import activity as record
from journey import cli
from journey.activity import (
    DONE,
    FAILED,
    PAUSED,
    RUNNING,
    STOPPED,
    Activity,
    how_ended,
    how_run_ended,
    running,
)
from journey.live.progress import DIED, progress
from journey.pipeline import walk_step

GONE = 2_000_000_000              # no process has this id


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=10)
        return self.now


def saved(space: AppSpace) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(space.activity.read_text())
    return data


def steps(space: AppSpace) -> list[tuple[str, str]]:
    return [(s["key"], s["status"]) for s in saved(space)["steps"]]


def test_a_command_writes_its_plan_its_step_and_how_far_it_is(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    doing = Activity(space.activity, Clock())
    doing.begin("build", "Modules run", [("walk:light", "Light walk")])
    second = walk_step(CAPTURE_WALK)                     # ("walk:capture", "Second pass ...")
    doing.plan([second, ("judge", "Modules"), ("walk:light", "again")])
    assert saved(space)["state"] == RUNNING
    assert saved(space)["pid"] == os.getpid()
    assert steps(space) == [("walk:light", "todo"), (second[0], "todo"), ("judge", "todo")]
    doing.step("walk:light")
    doing.step(second[0])                                # the one before it is done
    assert steps(space) == [("walk:light", "done"), (second[0], "now"), ("judge", "todo")]
    doing.step("judge")
    doing.progress(3, 30, "Save an article")
    judge = saved(space)["steps"][2]
    assert (judge["done"], judge["total"], judge["item"]) == (3, 30, "Save an article")
    assert judge["started_at"] > saved(space)["steps"][0]["started_at"]
    doing.step("walk:by-ear", "By ear walk")             # a step no plan named is added
    assert steps(space)[-1] == ("walk:by-ear", "now")
    doing.end()
    assert saved(space)["state"] == DONE
    assert saved(space)["ended_at"]
    assert all(status == "done" for _, status in steps(space))


def test_a_command_that_did_not_finish_says_how_and_where(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    doing = Activity(space.activity, Clock())
    doing.begin("build", "Modules run", [("walk:light", "Light walk"), ("judge", "Modules")])
    doing.step("walk:light")
    doing.note("no new journey for 120 s (rule: 120 s)")     # an ordinary end: nothing to say
    doing.note("paused: the plan's limit was reached")
    doing.note("stopped by a person")                        # less bad: the pause stands
    doing.end()
    assert saved(space)["state"] == PAUSED
    assert saved(space)["outcome"] == "paused: the plan's limit was reached"
    assert steps(space) == [("walk:light", "now"), ("judge", "todo")]     # where it stopped


@pytest.mark.parametrize(("stopped", "kind"), [
    ("no new journey for 120 s (rule: 120 s)", DONE), ("", DONE),
    ("paused: the plan's limit was reached", PAUSED),
    ("the model or the phone failed 3 times in a row", FAILED),
    ("no answer from the model in 3 rounds in a row", FAILED),
    ("stopped by a person", STOPPED),
    ("stopped by a person (`journey stop`) before this walk began", STOPPED),
])
def test_a_stages_own_words_say_how_it_ended(stopped: str, kind: str) -> None:
    assert how_ended(stopped) == kind


FINDER, WALKER = "journey_finder.researcher", "journey_walker.explore.agent"
# Every way a stage says it ended: the file that says it, its words as they stand in that
# file, one whole sentence of it, and what journey takes it to mean. The words are looked
# for in the file, so a sentence worded anew in a sister package fails here.
ENDINGS = [
    (FINDER, "round limit reached (",
     "round limit reached (12); found 12 of an estimated 15 journeys", DONE),
    (FINDER, '"stopped by a person"', "stopped by a person", STOPPED),
    (FINDER, 'f"paused: {err}"', "paused: Claude plan limit: resets at 5 pm", PAUSED),
    (FINDER, "no answer from the model in ",
     "no answer from the model in 2 rounds in a row", FAILED),
    (FINDER, "no new journey in ",
     "no new journey in 2 rounds in a row (40 s; rule: 2 rounds and 30 s); found 12 of an "
     "estimated 15 journeys", DONE),
    (FINDER, "no new journey in ",                # as an earlier finder worded its estimate
     "no new journey in 2 rounds in a row (40 s; rule: 2 rounds and 30 s); about 12 "
     "journeys in all", DONE),
    (WALKER, 'ONLY_DONE = "walked the named journeys"', "walked the named journeys", DONE),
    (WALKER, "looked around for ",
     "looked around for 40 moves and found nothing new to walk", DONE),
    (WALKER, "no new journey or screen for ",
     "no new journey or screen for 120 s (rule: 120 s)", DONE),
    (WALKER, '"stopped by a person"', "stopped by a person", STOPPED),
    (WALKER, "the model or the phone failed ",
     "the model or the phone failed 3 times in a row", FAILED),
    (WALKER, 'f"paused: {err}"', "paused: the plan's limit was reached", PAUSED),
    (WALKER, 'f"failed: {err}"', "failed: org.example is gone after the reset", FAILED),
    (WALKER, "failed: the phone could not be put back to the ",
     "failed: the phone could not be put back to the snapshot, so nothing more was walked "
     "on it (the emulator did not come back)", FAILED),
    (WALKER, "failed: the phone could not be put back after the look in Settings ",
     "failed: the phone could not be put back after the look in Settings and menus, so no "
     "journey was walked on it (pm clear failed)", FAILED),
    # nothing was walked: not "done", and not exit code 0
    (WALKER, "stopped: the app cannot be used signed out without ",
     "stopped: the app cannot be used signed out without an account at its first screens, "
     "so no journey was walked", FAILED),
    (WALKER, '"stopped at once by a person"', "stopped at once by a person", STOPPED),
    (WALKER, 'f"failed: {type(err).__name__}: {err}"', "failed: OSError: disk full", FAILED),
    ("journey.pipeline", "stopped by a person (`journey stop`) before this walk began",
     "stopped by a person (`journey stop`) before this walk began", STOPPED),
]


@pytest.mark.parametrize(("module", "words", "stopped", "kind"), ENDINGS)
def test_every_ending_a_stage_can_give_is_read_right(module: str, words: str, stopped: str,
                                                     kind: str) -> None:
    origin = importlib.util.find_spec(module).origin          # type: ignore[union-attr]
    assert origin is not None
    assert words in Path(origin).read_text(encoding="utf-8"), f"{module} no longer says it"
    assert how_ended(stopped) == kind
    assert how_run_ended(stopped) == kind


def test_a_walk_with_nothing_walked_fails_the_command() -> None:
    wall = ("stopped: the app cannot be used signed out without an account at its first "
            "screens, so no journey was walked")
    assert cli.exit_code(wall) == 1
    assert not cli.ran_its_course(wall)


def test_a_saved_run_that_never_said_how_it_ended_was_killed() -> None:
    assert how_run_ended("") == FAILED                   # run.json of a run that was killed
    assert how_ended("") == DONE                         # a stage with nothing to say


def test_a_second_command_never_writes_over_a_living_ones_record(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    first = Activity(space.activity, pid=os.getppid())       # another process, and alive
    first.begin("explore", "Walk of the app", [("explore", "Walk the app")])
    second = Activity(space.activity)
    second.begin("build", "Modules run")
    second.step("judge", "Modules")
    second.end()
    assert saved(space)["command"] == "explore"
    assert saved(space)["state"] == RUNNING
    # the record of a command that is gone is fair game: the system let go of its lock
    first._let_go()
    second = Activity(space.activity)
    second.begin("build", "Modules run")
    assert saved(space)["command"] == "build"


def test_a_dead_commands_process_id_given_to_another_process_does_not_keep_it_alive(
        tmp_path: Path) -> None:
    """A command that was killed leaves a record that never says how it ended. Its process
    id may later be some other process. Alive goes by the lock the command held, which
    the system let go of when it died: it is shown as died, and the next command's
    record is kept."""
    space = AppSpace(tmp_path)
    killed = Activity(space.activity, pid=os.getppid())      # an id that is alive: reused
    killed.begin("explore", "Walk of the app", [("explore", "Walk the app")])
    killed._let_go()                                         # the process is gone
    assert not record.live(space.activity, saved(space))
    assert progress(space)["state"] == DIED                  # type: ignore[index]
    nxt = Activity(space.activity)
    nxt.begin("research", "Research")
    assert saved(space)["command"] == "research"
    assert progress(space)["state"] == RUNNING               # type: ignore[index]
    nxt.end()
    assert progress(space)["state"] == DONE                  # type: ignore[index]


def test_a_stage_inside_a_larger_command_joins_its_record(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    with running(space, "run", "Full run", [("research", "Research")]) as outer:
        outer.step("research")
        with running(space, "explore", "Walk of the app", [("explore", "Walk the app")]) as inner:
            assert inner is outer
            inner.step("explore")
        assert saved(space)["state"] == RUNNING              # the inner one ends nothing
        assert saved(space)["title"] == "Full run"
    assert saved(space)["state"] == DONE
    assert steps(space) == [("research", "done"), ("explore", "done")]


def test_a_command_that_raises_is_recorded_as_failed(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    def breaks() -> None:
        with running(space, "build", "Modules run") as doing:
            doing.step("judge", "Modules")
            raise RuntimeError("the phone went away")

    with pytest.raises(RuntimeError):
        breaks()
    assert saved(space)["state"] == FAILED
    assert saved(space)["outcome"] == "failed: the phone went away"
    with pytest.raises(KeyboardInterrupt), running(space, "build", "Modules run"):
        raise KeyboardInterrupt
    assert saved(space)["state"] == STOPPED
    assert record.read(tmp_path / "nothing.json") is None


# ---- the picture the views show ---------------------------------------------------------------
def at(minutes: int) -> str:
    return (datetime.now(UTC) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def step(key: str, label: str, status: str, started: str = "", **more: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "status": status, "started_at": started,
            "ended_at": "", "done": 0, "total": 0, "item": "", **more}


def write_record(space: AppSpace, pid: int, all_steps: list[dict[str, Any]],
                 **more: Any) -> None:
    write_json(space.activity, {"schema": 1, "command": "build", "title": "Modules run",
                                "pid": pid, "state": RUNNING, "outcome": "",
                                "started_at": at(-30), "updated_at": at(-1), "ended_at": "",
                                "steps": all_steps, **more})


def walk_list(space: AppSpace, walk: str, changed: str, statuses: list[str]) -> None:
    folder = space.walk(walk)
    folder.root.mkdir(parents=True, exist_ok=True)
    write_json(folder.book, {"phase": "explore", "updated_at": changed, "journeys": [
        {"id": f"j{i}", "name": f"Journey {i}", "status": s} for i, s in enumerate(statuses)]})


def test_a_walks_progress_comes_from_that_walks_own_list(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    assert progress(space) is None                           # nothing ever ran
    write_record(space, os.getpid(), [
        step("walk:light", "Light walk", "done", at(-30)),
        step(*walk_step(CAPTURE_WALK), "now", at(-10), total=3),
        step("judge", "Modules", "todo")])
    walk_list(space, "light", at(-12), ["completed", "completed", "blocked"])
    walk_list(space, CAPTURE_WALK, at(-20), ["completed"] * 3)       # the last time
    picture = progress(space)
    assert picture is not None
    assert (picture["state"], picture["inferred"]) == (RUNNING, False)
    plain, second, judge = picture["steps"]
    assert (plain["done"], plain["total"]) == (3, 3)
    # the second pass's list is still the one an earlier build left: not this step's numbers
    assert (second["done"], second["total"], second["item"]) == (0, 3, "")
    assert picture["walk"] == ""                             # nothing of its own to show yet
    walk_list(space, CAPTURE_WALK, at(-2), ["completed", "walking", "proposed"])
    second = progress(space)["steps"][1]                     # type: ignore[index]
    assert (second["done"], second["total"], second["item"]) == (1, 3, "Journey 1")
    assert progress(space)["walk"] == CAPTURE_WALK           # type: ignore[index]
    assert (judge["status"], judge["done"]) == ("todo", 0)
    (space.root / "stop").write_text("stop")
    assert progress(space)["stop_requested"] is True         # type: ignore[index]


def test_a_walk_that_goes_on_counts_only_what_ended_in_this_step(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    write_record(space, os.getpid(), [step("explore", "Walk", "now", at(-10))])
    write_json(space.book, {"phase": "explore", "updated_at": at(-1), "journeys": [
        {"id": "a", "name": "A", "status": "completed", "updated_at": at(-600)},
        {"id": "b", "name": "B", "status": "completed", "updated_at": at(-600)},
        {"id": "c", "name": "C", "status": "partial", "updated_at": at(-5)},
        {"id": "d", "name": "D", "status": "walking", "updated_at": at(-2)}]})
    walk = progress(space)["steps"][0]                       # type: ignore[index]
    assert (walk["done"], walk["total"], walk["ended_here"]) == (3, 4, 1)


def test_walking_named_tasks_again_does_not_count_their_earlier_results(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    write_record(space, os.getpid(), [{**step("explore", "Walk", "now", at(-10)), "total": 3}])
    write_json(space.book, {"phase": "explore", "updated_at": at(-1), "journeys": [
        {"id": "a", "name": "A", "status": "completed", "updated_at": at(-5)},
        {"id": "b", "name": "B", "status": "walking", "updated_at": at(-2)},
        {"id": "c", "name": "C", "status": "completed", "updated_at": at(-600)},
        {"id": "d", "name": "D", "status": "completed", "updated_at": at(-600)}]})
    walk = progress(space)["steps"][0]                       # type: ignore[index]
    assert (walk["done"], walk["total"], walk["ended_here"]) == (1, 3, 1)


def test_a_command_whose_process_is_gone_is_said_to_have_died(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    write_record(space, GONE, [step("judge", "Modules", "now", at(-10), done=4, total=30)])
    picture = progress(space)
    assert picture is not None
    assert picture["state"] == DIED
    assert (picture["steps"][0]["done"], picture["steps"][0]["total"]) == (4, 30)
    assert picture["walk"] == ""
    # one that ended says how in its own words
    write_record(space, GONE, [step("judge", "Modules", "now", at(-10))], state=PAUSED,
                 ended_at=at(-1), outcome="paused: the plan's limit")
    ended = progress(space)
    assert ended is not None
    assert (ended["state"], ended["outcome"]) == (PAUSED, "paused: the plan's limit")
    assert ended["stop_requested"] is False


def test_the_walk_of_the_whole_list_and_research_read_the_real_list(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    write_json(space.book, {"phase": "explore", "phase_detail": "walking: Save",
                            "updated_at": at(-1), "journeys": [
                                {"id": "a", "name": "Search", "status": "completed"},
                                {"id": "b", "name": "Save", "status": "walking"},
                                {"id": "c", "name": "Share", "status": "proposed"},
                                {"id": "d", "name": "Sync", "status": "out_of_scope"}]})
    write_record(space, os.getpid(), [step("explore", "Walk the app", "now", at(-20))])
    walk = progress(space)["steps"][0]                       # type: ignore[index]
    assert (walk["done"], walk["total"], walk["item"]) == (1, 3, "Save")   # sign-in ones apart
    write_json(space.book, {**json.loads(space.book.read_text()), "phase": "research",
                            "phase_detail": "round 2: gaps"})
    write_record(space, os.getpid(), [step("research", "Research", "now", at(-20))])
    found = progress(space)["steps"][0]                      # type: ignore[index]
    assert (found["done"], found["total"], found["item"]) == (3, 0, "round 2: gaps")


def test_with_no_record_a_walk_that_is_going_on_is_still_found(tmp_path: Path) -> None:
    """A command started by a journey from before the record existed."""
    space = AppSpace(tmp_path)
    walk_list(space, "large-text", at(-1), ["completed", "walking", "proposed"])
    picture = progress(space)
    assert picture is not None
    assert (picture["state"], picture["inferred"], picture["walk"]) == (RUNNING, True,
                                                                      "large-text")
    only = picture["steps"][0]
    assert (only["label"], only["done"], only["total"], only["item"]) == (
        "Large text walk", 1, 3, "Journey 1")
    # a list that has been quiet for long is not going on
    walk_list(space, "large-text", at(-40), ["completed", "walking", "proposed"])
    assert progress(space) is None


def test_a_command_that_has_ended_is_never_shown_as_running(tmp_path: Path) -> None:
    """Once there is a record, it is all that is gone by. A file that changed a minute ago
    (the results a build just saved, a list a crashed walk left "being walked") does not
    turn a command that has ended back into one that runs."""
    space = AppSpace(tmp_path)
    walk_list(space, "large-text", at(-1), ["completed", "walking", "proposed"])
    write_json(space.results, {"at": at(-1), "journeys": {
        "j0": {"results": {"layout": {"at": at(-1), "walk": "large-text"}}}}})
    write_record(space, GONE, [], state=DONE, ended_at=at(-2))
    picture = progress(space)
    assert picture is not None
    assert (picture["state"], picture["inferred"]) == (DONE, False)
    write_record(space, GONE, [])                            # it never said how it ended
    assert progress(space)["state"] == DIED                  # type: ignore[index]


def test_with_no_record_judging_is_found_from_the_results_it_saves(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    walk_list(space, "motion", at(-10), ["completed", "completed", "completed"])
    folder = space.walk("motion")
    write_json(folder.book, {**json.loads(folder.book.read_text()), "phase": "explore done"})
    write_json(space.results, {"at": at(-1), "journeys": {
        "j0": {"results": {"motion": {"at": at(-2), "walk": "motion"},
                           "words": {"at": at(-1), "walk": "motion"}}},
        "j1": {"results": {"keys": {"at": at(-60), "walk": "motion"}}}}})   # an earlier build
    walk_list(space, "light", at(-1), ["completed"])         # another walk, made meanwhile
    other = space.walk("light")
    write_json(other.book, {**json.loads(other.book.read_text()), "phase": "explore done"})
    picture = progress(space)
    assert picture is not None
    assert (picture["state"], picture["inferred"], picture["walk"]) == (RUNNING, True, "")
    only = picture["steps"][0]
    assert (only["key"], only["label"], only["done"], only["total"]) == ("judge", "Modules", 1, 3)
    write_json(space.results, {"at": at(-40), "journeys": {}})   # quiet for long: over
    assert progress(space) is None

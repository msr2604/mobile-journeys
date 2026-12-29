"""`journey check`: from an app to its report in one go. Every stage is a stand-in here: no
phone, no model, no network."""

import argparse
import json
from pathlib import Path
from typing import Any

import mobile_app_depot as mab
import pytest
from journey_core.errors import ConfigError
from journey_core.platform import ANDROID

from journey import builder, builds, checkup, cli, pipeline
from journey.activity import read as read_activity
from journey.catalog import Platform
from journey.config import load_settings
from test_builder import APP, BOOK, Workspace, app_with_run, write_json

SEARCH = BOOK["journeys"][0]
QUIET = "no new journey for 121 s (rule: 120 s)"


def task(name: str, status: str = "proposed", importance: float = 0.5,
         **more: Any) -> dict[str, Any]:
    return {**SEARCH, "id": name, "name": name, "status": status, "importance": importance,
            "run_id": "", **more}


class Stages:
    """Stands in for the stages; `calls` is what was started, in order."""

    def __init__(self, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[Any] = []
        self.space = Workspace(home).app(APP, Platform.ANDROID)
        app_with_run(self.space.root)
        self.research_ends, self.walk_ends, self.status = QUIET, "walked them", "completed"
        self.found = [task("search", importance=0.9)]
        self.built = pipeline.build
        monkeypatch.setenv("JOURNEY_HOME", str(home))
        monkeypatch.setattr(pipeline, "check_phone", lambda *a, **k: self.calls.append("phone"))
        monkeypatch.setattr(pipeline, "research", self.research)
        monkeypatch.setattr(pipeline, "explore", self.explore)
        monkeypatch.setattr(pipeline, "build", self.build)
        # the one default module that needs no model
        keys = [p for p in cli.modules.picks() if p.key == "keys"]
        monkeypatch.setattr(cli.modules, "picks", lambda text="": keys)

    def list(self, *tasks: dict[str, Any], phase: str = "research done",
             detail: str = QUIET) -> None:
        write_json(self.space.book, {"app": APP.id, "platform": "android", "phase": phase,
                                     "phase_detail": detail, "journeys": list(tasks)})

    def research(self, ctx: Any) -> Any:
        self.calls.append("research")
        self.list(*self.found, detail=self.research_ends)
        return argparse.Namespace(journeys=len(self.found), rounds=1, probes=1,
                                  stopped=self.research_ends)

    def explore(self, ctx: Any, *a: Any, journey_ids: Any = (), **k: Any) -> Any:
        self.calls.append(("walk", tuple(journey_ids)))
        now = [{**j, "status": self.status, "run_id": SEARCH["run_id"]}
               if j["id"] in journey_ids else j
               for j in (cli.read_book(self.space) or {})["journeys"]]
        self.list(*now, phase="explore done", detail=self.walk_ends)
        return argparse.Namespace(moves=3, stopped=self.walk_ends)

    def build(self, ctx: Any, picked: Any, ids: Any, **k: Any) -> Any:
        self.calls.append(("judge", tuple(ids), k["walk"]))
        return self.built(ctx, picked, ids, **k)

    @property
    def report(self) -> Path:
        return self.space.root / "wcag-2.1-aa.html"


@pytest.fixture
def stages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Stages:
    return Stages(tmp_path, monkeypatch)


CHECK = ["check", "wikipedia", "--platform", "android"]


def test_it_goes_from_an_app_to_its_report(stages: Stages) -> None:
    assert cli.main([*CHECK, "--yes"]) == 0
    # the phone is asked for before research, which costs; judging never needs it
    assert stages.calls == ["phone", "research", ("walk", ("search",)),
                            ("judge", ("search",), False)]
    assert "2.1.1" in stages.report.read_text()
    record = read_activity(stages.space.activity) or {}
    assert (record["command"], record["state"]) == ("check", "done")
    # and again: nothing is left to do but the report, so nothing is asked or walked
    stages.calls.clear()
    stages.report.unlink()
    assert cli.main(CHECK) == 0
    assert stages.calls == [("judge", ("search",), False)]
    assert stages.report.exists()


def test_the_plan_starts_nothing(stages: Stages, capsys: Any) -> None:
    assert cli.main([*CHECK, "--plan"]) == 0
    assert stages.calls == []
    out = capsys.readouterr().out
    assert "at API prices" in out
    assert "Likely time" in out


def test_nothing_starts_before_a_yes(stages: Stages, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert cli.main(CHECK) == 2                              # a script must say --yes
    assert "--yes" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda ask: "")
    assert cli.main(CHECK) == 0
    assert "nothing was started" in capsys.readouterr().out
    assert stages.calls == []


@pytest.mark.parametrize(("ended", "code"), [
    ("paused: the plan's limit was reached", 3), ("stopped by a person", 0),
    ("the model or the phone failed 3 times in a row", 1)])
@pytest.mark.parametrize("stage", ["research_ends", "walk_ends"])
def test_half_a_check_gives_no_report_and_can_be_carried_on(
        stages: Stages, capsys: Any, stage: str, ended: str, code: int) -> None:
    setattr(stages, stage, ended)
    if stage == "walk_ends":
        stages.status = "proposed"                           # put back in the queue
    assert cli.main([*CHECK, "--yes"]) == code
    assert not stages.report.exists()
    assert "no report was written. Run the same command again" in capsys.readouterr().err
    assert not any(c[0] == "judge" for c in stages.calls)
    setattr(stages, stage, QUIET)
    stages.status = "completed"
    stages.calls.clear()
    assert cli.main([*CHECK, "--yes"]) == 0
    assert ("research" in stages.calls) == (stage == "research_ends")
    assert stages.report.exists()


def test_a_stop_while_judging_gives_no_report(stages: Stages, monkeypatch: Any) -> None:
    def stopped(ctx: Any, *a: Any, **k: Any) -> dict[str, Any]:
        (ctx.space.root / "stop").write_text("stop\n")
        return {}
    monkeypatch.setattr(pipeline, "build", stopped)
    assert cli.main([*CHECK, "--yes"]) == 0
    assert not stages.report.exists()


def test_no_task_finished_is_no_report_and_no_success(stages: Stages, capsys: Any) -> None:
    stages.status = "blocked"
    assert cli.main([*CHECK, "--yes"]) == 1
    assert "nothing to check" in capsys.readouterr().err
    assert not stages.report.exists()


def test_an_empty_search_says_where_to_look_next(stages: Stages, capsys: Any) -> None:
    stages.found = []
    assert cli.main([*CHECK, "--yes"]) == 2
    assert "journey explore wikipedia --platform android" in capsys.readouterr().err
    stages.calls.clear()
    assert cli.main([*CHECK, "--yes"]) == 2                  # and does not search twice
    assert "research" not in stages.calls


def test_a_wrong_report_name_is_refused_before_anything(stages: Stages, tmp_path: Path) -> None:
    for name in ("x.pdf", "no-such-folder/x.html"):
        assert cli.main([*CHECK, "--yes", "--save", str(tmp_path / name)]) == 2
    assert cli.main([*CHECK, "--yes", "--tasks", "0"]) == 2
    assert stages.calls == []


def test_a_new_build_is_walked_again_and_the_one_already_walked_is_not(
        stages: Stages, monkeypatch: Any, tmp_path: Path) -> None:
    stages.list(task("search", "completed", run_id=SEARCH["run_id"]), phase="explore done")
    run = stages.space.runs / SEARCH["run_id"]
    write_json(run / "run.json", {"app_version": "1.0"})

    def handed(version: str) -> None:
        build = mab.Build(mab.Platform.ANDROID, "org.wikipedia", "W", version, "7",
                          (Path("a.apk"),), ("0" * 64,))
        monkeypatch.setattr(builds, "add", lambda *a, **k: builds.Added(APP, build, False))
    file = tmp_path / "w.apk"
    file.write_bytes(b"")
    handed("1.0")
    assert cli.main(["check", str(file), "--yes"]) == 0
    assert not any(c[0] == "walk" for c in stages.calls)
    handed("2.0")
    assert cli.main(["check", str(file), "--yes"]) == 0
    assert ("walk", ("search",)) in stages.calls


def test_a_build_for_a_real_iphone_is_refused(stages: Stages, monkeypatch: Any,
                                              tmp_path: Path, capsys: Any) -> None:
    build = mab.Build(mab.Platform.IOS, "org.wikimedia.wikipedia", "W", "1", "1",
                      (Path("a.ipa"),), ("0" * 64,), extra={"platforms": "iPhoneOS"})
    monkeypatch.setattr(builds, "add", lambda *a, **k: builds.Added(APP, build, False))
    file = tmp_path / "w.ipa"
    file.write_bytes(b"")
    assert cli.main(["check", str(file), "--yes"]) == 2
    assert "built for the simulator" in capsys.readouterr().err
    assert stages.calls == []


def test_the_platform_is_never_guessed(tmp_path: Path) -> None:
    home = Workspace(tmp_path)
    with pytest.raises(ConfigError, match="--platform android or --platform ios"):
        builds.find(home, "wikipedia")
    assert builds.find(home, "wikipedia", platform=Platform.IOS)[1] is Platform.IOS
    assert builds.find(home, "org.wikimedia.wikipedia")[1] is Platform.IOS
    assert builds.find(home, "org.wikipedia")[1] is Platform.ANDROID
    with pytest.raises(ConfigError, match="known apps"):
        builds.find(home, "nothing.apk")


def test_the_plan_takes_the_most_important_and_leaves_out_what_needs_an_account() -> None:
    book = {"journeys": [task("low", importance=0.1), task("top", "completed", 0.9),
                         task("mid", importance=0.5), task("in", needs_account=True),
                         task("gone", "removed"), task("out", "out_of_scope")]}
    p = checkup.plan(book, "android", 2, current=("top",))
    assert (p.tasks, p.walk, p.judge, p.known) == (("top", "mid"), ("mid",), 1, 3)
    assert not p.idle
    assert checkup.plan(book, "android", 1, current=("top",)).idle
    assert checkup.plan(None, "ios", 5).research


@pytest.mark.parametrize("platform", ["android", "ios"])
def test_the_ranges_grow_with_the_tasks(platform: str) -> None:
    few, many = (checkup.plan(None, platform, n) for n in (5, 50))
    assert few.dollars[0] < few.dollars[1] < many.dollars[1]
    assert few.minutes[0] < few.minutes[1] < many.minutes[1]


def test_an_iphone_walk_is_not_told_to_save_a_snapshot(tmp_path: Path) -> None:
    """Simulators have none: the advice could not be followed (seen in the first real run)."""
    def warned(platform: Platform) -> str:
        return pipeline.Context(load_settings({}), Workspace(tmp_path), APP,
                                platform).snapshot_warning()
    assert "journey snapshot save" in warned(Platform.ANDROID)
    assert warned(Platform.IOS) == ""


def test_the_report_is_about_the_tasks_checked_now_and_nothing_older(
        stages: Stages, tmp_path: Path) -> None:
    """The first real run asked for 2 tasks and got a report on 17, most of them judged
    weeks before by older checks."""
    stages.found = [task("search", importance=0.9), task("later", importance=0.1)]
    assert cli.main([*CHECK, "--yes", "--tasks", "1"]) == 0
    saved = stages.space.results
    results = json.loads(saved.read_text())
    old = {"module": "colours", "walk": "light", "run": "20200101T000000Z", "verdict": "fails",
           "version": "1", "findings": [{"kind": "contrast", "severity": "serious",
                                         "where": "step 1 · Home", "detail": "an old one"}]}
    results["journeys"]["later"] = {"name": "Later", "results": {"colours": old}}
    results["journeys"]["search"]["results"]["colours"] = old
    write_json(saved, results)
    book = json.loads(stages.space.book.read_text())
    book["journeys"][1].update(status="completed", run_id=SEARCH["run_id"])
    write_json(stages.space.book, book)
    file = tmp_path / "r.md"
    assert cli.main([*CHECK, "--yes", "--tasks", "1", "--save", str(file)]) == 0
    text = file.read_text()
    assert "an old one" not in text
    assert "1 of the 2 known tasks" in text
    assert "of 2 journeys" not in text                       # no check is called half done


def test_a_check_in_code_that_cannot_tell_is_no_work_left(stages: Stages) -> None:
    """On iOS the keyboard check always says "not checked": the plan asked for a yes, and
    named a cost, with nothing left to do."""
    reader = next(m for m in cli.modules.ALL if m.key == "reader")
    picked = [*cli.modules.picks(), cli.modules.Pick(reader, "light")]
    done = task("search", "completed", run_id=SEARCH["run_id"])
    stages.list(done)
    filed = {"module": "reader", "walk": "light", "run": SEARCH["run_id"],
             "version": reader.version, "verdict": "check", "findings": []}
    keys = {**filed, "module": "keys", "verdict": "not checked"}

    def current(**results: Any) -> set[str]:
        write_json(stages.space.results, {"journeys": {"search": {"results": results}}})
        return builder.up_to_date(stages.space, {"journeys": [done]}, picked, ANDROID)
    assert current(reader=filed, keys=keys) == {"search"}
    assert current(reader={**filed, "version": "old"}, keys=keys) == set()
    assert current(keys=keys) == set()


def test_the_range_holds_what_a_small_check_really_took() -> None:
    """The first real run, 2 tasks on an iPhone simulator, took 11 minutes and $2.80. The
    plan had said $1 to $2: it left out the walk's start, and that single tasks vary."""
    two = checkup.Plan("ios", 2, tasks=("a", "b"), known=37, walk=("a", "b"), judge=2)
    assert two.dollars[0] < 2.80 < two.dollars[1]
    assert two.minutes[0] < 11 < two.minutes[1]
    # and a check that walks nothing pays for no start
    assert checkup.Plan("ios", 2, tasks=("a", "b"), judge=2).dollars[1] < 1.5

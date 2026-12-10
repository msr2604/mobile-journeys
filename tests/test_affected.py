"""After a fix, walk again only the journeys it can touch: `journey affected` finds them
from the files that changed (files -> the screens defined in them -> the walks that showed
those screens), and `journey explore --journey` walks just those."""

import json
from pathlib import Path

import pytest
from journey_core.book import BookStore, JourneyOp, Origin, Status, read_book, write_json
from journey_core.errors import ConfigError, PlanLimitError
from journey_core.testing import FakeClock, FakeLLM
from journey_core.workspace import AppSpace, Workspace
from journey_walker.explore.agent import ONLY_DONE

from journey import builder, cli, pipeline
from journey.catalog import Platform, find_app
from journey.coverage import Seen, affected, screens_by_journey
from journey.live import app_state
from journey.live.terminal import render
from journey.source import SourceMap, SourceScreen, changed_files, checkout
from test_fresh_start import context, model, phone, set_up

APP = find_app("wikipedia")


def source_map() -> SourceMap:
    return SourceMap("wikipedia", "android", "", "abc", "Main", [
        SourceScreen("Main", "activity", "app/main/MainActivity.kt", 1),
        SourceScreen("Search", "activity", "app/search/SearchActivity.kt", 1),
        SourceScreen("Results", "fragment", "app/search/SearchActivity.kt", 40),
        SourceScreen("Settings", "activity", "app/settings/SettingsActivity.kt", 1),
        SourceScreen("Theme", "compose", "app/settings/Nav.kt", 9, texts=["App theme"]),
        SourceScreen("Donate", "activity", "app/donate/DonateActivity.kt", 1)], [])


# ---- files -> screens -> journeys ---------------------------------------------------
def test_a_changed_file_reaches_the_journeys_whose_walks_showed_a_screen_it_defines() -> None:
    walked = {"search": {"Main", "Search", "Results"}, "theme": {"Main", "Settings", "Theme"}}
    found = affected(source_map(), ["app/search/SearchActivity.kt"], walked)
    assert found.journeys == {"search": ["Results", "Search"]}
    assert found.files == {"app/search/SearchActivity.kt": ["Results", "Search"]}
    assert found.unmatched == []


def test_a_file_that_defines_no_screen_is_reported_never_dropped() -> None:
    found = affected(source_map(), ["app/net/Http.kt", "app/settings/Nav.kt"],
                     {"theme": {"Theme"}})
    assert found.unmatched == ["app/net/Http.kt"]
    assert found.journeys == {"theme": ["Theme"]}


def test_a_changed_screen_no_walk_showed_is_named() -> None:
    found = affected(source_map(), ["app/donate/DonateActivity.kt"], {"search": {"Main"}})
    assert found.journeys == {}
    assert found.not_walked == ["Donate"]


def test_files_given_from_the_top_of_the_repository_match_a_map_read_in_a_subfolder() -> None:
    found = affected(source_map(), ["./android/app/main/MainActivity.kt", "ios/App.swift"],
                     {"search": {"Main"}}, prefix="android")
    assert found.journeys == {"search": ["Main"]}
    assert found.unmatched == ["ios/App.swift"]          # outside the code that was read


def test_each_journey_keeps_the_screens_its_own_steps_showed() -> None:
    steps = [{"journey_id": ""}, {"journey_id": "search"}, {"journey_id": "theme"}]
    seen = [Seen(("Main",)), Seen(("Main", "Search")), Seen(("Settings",), by_text=("Theme",))]
    assert screens_by_journey(steps, seen) == {"search": {"Main", "Search"},
                                               "theme": {"Settings", "Theme"}}


# ---- the command ---------------------------------------------------------------------
def walked_app(tmp_path: Path) -> AppSpace:
    """Wikipedia with three journeys, two of them walked in one run."""
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    with BookStore(space, clock=FakeClock().now) as store:
        book = store.open(APP.id, "android")
        for name, importance in (("Search", 0.9), ("Change theme", 0.5), ("Donate", 0.2)):
            op = JourneyOp.parse({"op": "add", "name": name, "importance": importance})
            assert op is not None
            book.apply(op, "research", Origin.RESEARCH)
        for journey_id in ("search", "change-theme"):
            book.start_walk(journey_id, "r1", "explorer")
            book.set_status(journey_id, Status.COMPLETED, "shown", "explorer", "r1")
    write_json(space.source, source_map().to_dict())
    run = space.run("r1")
    run.root.mkdir(parents=True)
    rows = [("", ["Main"]), ("search", ["Main", "Search"]), ("search", ["Main", "Results"]),
            ("change-theme", ["Main", "Settings"])]
    run.steps.write_text("".join(json.dumps({"seq": n, "journey_id": j, "showing": s}) + "\n"
                                 for n, (j, s) in enumerate(rows, start=1)))
    write_json(run.meta, {"run_id": "r1", "app_version": "1.0"})
    return space


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    walked_app(tmp_path)
    return tmp_path


def test_the_command_names_each_journey_its_screens_the_unmatched_files_and_what_to_run(
        home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["affected", "wikipedia", "--files", "app/main/MainActivity.kt",
                     "app/search/SearchActivity.kt", "app/net/Http.kt"]) == 0
    out = capsys.readouterr().out
    assert "2 walked journeys can be touched by 3 changed files" in out
    assert "  Search  id: search\n    Main  (app/main/MainActivity.kt)\n" \
           "    Results  (app/search/SearchActivity.kt)\n" in out
    assert "  Change theme  id: change-theme\n" in out
    assert "files that define no known screen (1):\n  app/net/Http.kt" in out
    assert "shared code, networking" in out
    assert out.rstrip().endswith(
        "journey explore wikipedia --journey search --journey change-theme")


def test_the_command_answers_as_json_for_a_script(
        home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["affected", "wikipedia", "--files", "app/settings/Nav.kt", "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["journeys"] == {}
    assert answer["not_walked"] == ["Theme"]             # a walk never showed its words
    assert answer["command"] == ""
    assert "cannot see" in answer["note"]


def test_a_diff_is_read_with_git_and_nothing_is_changed(
        home: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[tuple[str, ...]] = []

    def git(*args: str, cwd: Path | None = None) -> str:
        calls.append(args)
        if args[0] == "rev-parse":
            return "\n"                                  # the map was read at the top
        return "app/settings/SettingsActivity.kt\nREADME.md\n"

    monkeypatch.setattr(checkout, "git", git)
    Workspace(home).checkout(APP.repo(Platform.ANDROID)).mkdir(parents=True)
    assert cli.main(["affected", "wikipedia", "--diff", "v1..v2", "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["journeys"] == {"change-theme": ["Settings"]}
    assert answer["unmatched"] == ["README.md"]
    assert {c[0] for c in calls} == {"rev-parse", "diff"}   # read only
    assert ("diff", "--name-only", "--no-relative", "v1..v2", "--") in calls


def test_a_diff_that_looks_like_an_option_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"A\.\.B"):
        changed_files(tmp_path, "--output=/tmp/x")


# ---- walking only the named journeys --------------------------------------------------
def test_only_the_named_journey_is_walked_again_and_the_others_keep_their_walk(
        tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path, status="completed"), phone(), {}
    set_up(device)
    device.save_snapshot("clean")
    result = pipeline.explore(ctx, llm=model(device, starts), device=device, snapshot="clean",
                              journey_ids=("search",))
    assert list(starts) == ["search"]                    # walked, though it was completed
    assert result.stopped == ONLY_DONE                   # and then no looking around
    book = read_book(ctx.space)
    assert book is not None
    french = next(j for j in book["journeys"] if j["id"] == "french")
    assert french["status"] == "completed"
    assert french["run_id"] == "run-1"


def test_an_unknown_journey_is_refused_before_the_phone_is_touched(tmp_path: Path) -> None:
    ctx, device = context(tmp_path), phone()
    # core words the refusal; journey's part is its hint, which must be in it
    with pytest.raises(ConfigError, match=r"\bnope\b.*`journey status wikipedia` shows "
                                          r"each journey's id"):
        pipeline.explore(ctx, llm=model(device, {}), device=device, journey_ids=("nope",))
    assert device.inputs == []


def test_build_and_explore_refuse_an_unknown_journey_the_same_way(tmp_path: Path) -> None:
    book = read_book(context(tmp_path).space)
    assert book is not None
    with pytest.raises(ConfigError, match=r"\bnope\b.*`journey status wikipedia`"):
        builder.journeys_of(book, ["nope"])


def test_the_journey_list_shows_each_id_whole_for_the_journey_option(tmp_path: Path) -> None:
    space = walked_app(tmp_path)
    text = render(app_state(Workspace(tmp_path), APP, Platform.ANDROID), width=40)
    lines = [line for line in text.splitlines() if "Change theme" in line or "id: " in line]
    assert any(line.endswith("id: change-theme") and len(line) <= 40 for line in lines)
    assert space.book.exists()


def test_a_named_journey_keeps_its_walk_and_verdict_until_its_own_walk_starts(
        tmp_path: Path) -> None:
    ctx, device = context(tmp_path, status="completed"), phone()
    set_up(device)
    device.save_snapshot("clean")
    limited = FakeLLM(lambda request: PlanLimitError("usage limit reached"))
    result = pipeline.explore(ctx, llm=limited, device=device, snapshot="clean",
                              journey_ids=("search",))
    assert result.stopped.startswith("paused")              # before any journey was walked
    book = read_book(ctx.space)
    assert book is not None
    search = next(j for j in book["journeys"] if j["id"] == "search")
    assert (search["status"], search["run_id"]) == ("completed", "run-1")
    run = ctx.space.latest_run()
    assert run is not None                                   # not a run of the whole list
    assert json.loads(run.meta.read_text())["extra"]["only"] == ["search"]


def test_a_run_of_named_journeys_is_not_shown_as_the_latest_full_run(tmp_path: Path) -> None:
    space = walked_app(tmp_path)
    named = space.run("r2")
    named.root.mkdir(parents=True)
    named.steps.write_text(json.dumps({"seq": 1, "journey_id": "search", "showing": ["Main"]})
                           + "\n")
    write_json(named.meta, {"run_id": "r2", "app_version": "1.0", "extra": {"only": ["search"]}})
    state = app_state(Workspace(tmp_path), APP, Platform.ANDROID)
    assert state["run"]["run_id"] == "r1"
    assert state["run"]["is_latest"] is True
    assert app_state(Workspace(tmp_path), APP, Platform.ANDROID, "r2")["run"]["run_id"] == "r2"


def test_a_file_named_another_way_still_matches_its_screens() -> None:
    found = affected(source_map(), ["./app/net/../search/SearchActivity.kt", "app//main/./X.kt"],
                     {"search": {"Search"}})
    assert found.journeys == {"search": ["Search"]}
    assert found.unmatched == ["app//main/./X.kt"]


def test_a_full_path_inside_the_code_matches_its_screens(
        home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = Workspace(home).checkout(APP.repo(Platform.ANDROID))
    code.mkdir(parents=True)
    assert cli.main(["affected", "wikipedia", "--files",
                     str(code / "app/search/SearchActivity.kt"), "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["journeys"] == {"search": ["Results", "Search"]}
    assert answer["unmatched"] == []


def test_a_diff_of_one_version_alone_is_refused(home: Path,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["affected", "wikipedia", "--diff", "HEAD"]) == 2
    assert "A..B" in capsys.readouterr().err

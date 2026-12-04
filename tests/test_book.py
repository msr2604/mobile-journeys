"""The journey list and its rules."""

import json
from pathlib import Path

import pytest

from fakes import FakeClock
from journey.book import (
    NO_SECOND_LOOK,
    Book,
    BookStore,
    JourneyOp,
    Origin,
    Status,
    Stopped,
    parse_ops,
    read_events,
)
from journey.errors import ConfigError
from journey.workspace import AppSpace


def add(name: str, **more: object) -> JourneyOp:
    op = JourneyOp.parse({"op": "add", "name": name, **more})
    assert op is not None
    return op


@pytest.fixture
def book() -> Book:
    return Book("demo", "android", clock=FakeClock().now)


def test_adding_a_journey_lists_it_most_important_first(book: Book) -> None:
    book.apply(add("Change the theme", importance=0.2), "research", Origin.RESEARCH)
    event = book.apply(add("Search and read", importance=0.9, steps=["open search", "type"]),
                       "research", Origin.RESEARCH)
    assert event is not None
    assert event.kind == "added"
    assert [j.name for j in book.journeys] == ["Search and read", "Change the theme"]
    assert book.journeys[0].id == "search-and-read"
    assert book.journeys[0].status is Status.PROPOSED


def test_adding_the_same_journey_again_updates_it_instead(book: Book) -> None:
    book.apply(add("Search and read", importance=0.5), "research", Origin.RESEARCH)
    again = book.apply(add("search & READ", importance=0.9,
                           sources=["https://example.org/help"], reason="help page"),
                       "research", Origin.RESEARCH)
    assert again is not None
    assert again.kind == "updated"
    assert len(book.journeys) == 1
    assert book.journeys[0].importance == 0.9
    assert book.journeys[0].evidence[0].source == "https://example.org/help"


def test_a_journey_that_needs_an_account_is_listed_but_never_walked(book: Book) -> None:
    book.apply(add("Sync reading lists", needs_account=True), "research", Origin.RESEARCH)
    book.apply(add("Search and read"), "research", Origin.RESEARCH)
    synced = book.get("sync-reading-lists")
    assert synced is not None
    assert synced.status is Status.OUT_OF_SCOPE
    walk = book.next_to_walk()
    assert walk is not None
    assert walk.name == "Search and read"


def test_learning_that_no_account_is_needed_puts_it_back_in_scope(book: Book) -> None:
    book.apply(add("Save an article", needs_account=True), "research", Origin.RESEARCH)
    op = JourneyOp.parse({"op": "update", "id": "save-an-article", "needs_account": False,
                          "reason": "the app saves it without signing in"})
    assert op is not None
    book.apply(op, "explorer", Origin.EXPLORER)
    saved = book.get("save-an-article")
    assert saved is not None
    assert saved.status is Status.PROPOSED


def test_an_update_filled_in_with_defaults_leaves_scope_and_ranking_alone(book: Book) -> None:
    """The reply schema makes every field required, so an update about something else still
    carries `needs_account: false` and `importance: 0`. Those are blanks, not news."""
    book.apply(add("Sync reading lists", needs_account=True, importance=0.6),
               "research", Origin.RESEARCH)
    book.apply(update("sync-reading-lists", name="", goal="", steps=[], needs_first="",
                      done_when="", importance=0, needs_account=False,
                      reason="a help page lists the sync options",
                      sources=["https://help.demo.org/sync"]),
               "research", Origin.RESEARCH, sighting="r2:help")
    synced = book.get("sync-reading-lists")
    assert synced is not None
    assert (synced.needs_account, synced.status) == (True, Status.OUT_OF_SCOPE)
    assert synced.importance == 0.6
    assert [e.source for e in synced.evidence] == ["https://help.demo.org/sync"]


def test_removal_keeps_the_journey_and_the_reason(book: Book) -> None:
    book.apply(add("Play a game"), "research", Origin.RESEARCH)
    op = JourneyOp.parse({"op": "remove", "id": "play-a-game", "reason": "not in this app"})
    assert op is not None
    event = book.apply(op, "explorer", Origin.EXPLORER)
    assert event is not None
    assert event.kind == "removed"
    assert book.journeys == []
    assert book.removed[0].outcome == "not in this app"


def test_a_completed_journey_cannot_be_removed(book: Book) -> None:
    book.apply(add("Search and read"), "research", Origin.RESEARCH)
    book.set_status("search-and-read", Status.COMPLETED, "article shown", "explorer")
    op = JourneyOp.parse({"op": "remove", "id": "search-and-read", "reason": "duplicate"})
    assert op is not None
    assert book.apply(op, "consolidate", Origin.RESEARCH) is None
    assert book.journeys[0].status is Status.COMPLETED


def test_a_new_walk_starts_a_new_strip_of_screenshots(book: Book) -> None:
    book.apply(add("Search and read"), "research", Origin.RESEARCH)
    book.start_walk("search-and-read", "run-1", "explorer")
    book.add_shot("search-and-read", "shots/0001.png", "Home", "tap Search", "", "explorer")
    book.add_shot("search-and-read", "shots/0002.png", "Search", "type", "", "explorer")
    book.start_walk("search-and-read", "run-2", "explorer")
    book.add_shot("search-and-read", "shots/0001.png", "Home", "tap Search", "", "explorer")
    journey = book.journeys[0]
    assert [s.seq for s in journey.shots] == [1]
    assert journey.run_id == "run-2"


def test_journeys_left_mid_walk_go_back_in_the_queue(book: Book) -> None:
    book.apply(add("Search and read"), "research", Origin.RESEARCH)
    book.start_walk("search-and-read", "run-1", "explorer")
    assert book.next_to_walk() is None
    assert book.reset_walks("explorer") == 1
    assert book.next_to_walk() is not None


def test_a_walk_the_run_did_not_get_to_the_end_of_is_walked_again(book: Book) -> None:
    """`journey stop`, failures in a row, or a second look the plan's limit cut off: run
    it again and it carries on with them."""
    for name in ("Stopped", "No second look", "Not shown", "Out of moves"):
        book.apply(add(name), "research", Origin.RESEARCH)
        book.start_walk(name.lower().replace(" ", "-"), "run-1", "explorer")
    book.set_status("stopped", Status.PARTIAL, "interrupted: stopped by a person", "explorer",
                    stopped_by=Stopped.INTERRUPTED)
    book.set_status("no-second-look", Status.COMPLETED, "shown", "explorer")
    book.set_verdict("no-second-look", False, f"{NO_SECOND_LOOK}plan limit", "verifier")
    book.set_status("not-shown", Status.COMPLETED, "shown", "explorer")
    book.set_verdict("not-shown", False, "the article is not open", "verifier")
    book.set_status("out-of-moves", Status.PARTIAL, "not finished", "explorer",
                    stopped_by=Stopped.OUT_OF_MOVES)
    assert book.reset_walks("explorer") == 2
    status = {j.id: j.status for j in book.journeys}
    assert status == {"stopped": Status.PROPOSED, "no-second-look": Status.PROPOSED,
                      "not-shown": Status.UNVERIFIED, "out-of-moves": Status.PARTIAL}


def test_malformed_changes_from_a_model_are_dropped_not_guessed() -> None:
    ops = parse_ops([{"op": "add"}, {"op": "explode", "name": "x"}, "nonsense",
                     {"op": "update", "name": "no id"},
                     {"op": "add", "name": "  Real   one  ", "importance": 7,
                      "steps": ["a", 3, ""]}])
    assert [o.name for o in ops] == ["Real one"]
    assert ops[0].importance == 1.0
    assert ops[0].steps == ("a",)


def test_every_change_is_saved_at_once_and_can_be_reopened(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    with BookStore(space, clock=FakeClock().now) as store:
        book = store.open("demo", "android")
        book.apply(add("Search and read", importance=0.9), "research", Origin.RESEARCH)
        book.set_phase("research", "round 1")
    saved = json.loads(space.book.read_text())
    assert saved["journeys"][0]["name"] == "Search and read"
    assert saved["phase"] == "research"
    assert [e["kind"] for e in read_events(space)] == ["added", "phase"]
    again = BookStore(space).open("demo", "android")
    assert again.journeys[0].id == "search-and-read"
    assert again.seq == 2
    assert not list(tmp_path.glob(".*.tmp"))        # no half-written files left behind


def test_only_one_process_may_write_an_apps_book(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    first = BookStore(space)
    first.open("demo", "android")
    with pytest.raises(ConfigError, match="another journey process"):
        BookStore(space).open("demo", "android")
    first.close()
    BookStore(space).open("demo", "android")          # free again once the first is closed


def test_a_removed_journey_is_not_new_when_it_is_added_again(book: Book) -> None:
    book.apply(add("Save an article"), "research", Origin.RESEARCH)
    gone = JourneyOp.parse({"op": "remove", "id": "save-an-article", "reason": "duplicate"})
    assert gone is not None
    book.apply(gone, "consolidate", Origin.RESEARCH)
    assert book.apply(add("Save an article"), "research", Origin.RESEARCH) is None
    assert book.journeys == []
    assert [j.id for j in book.removed] == ["save-an-article"]


def test_a_journey_found_to_need_an_account_mid_walk_is_never_walked_again(book: Book) -> None:
    book.apply(add("Sync lists"), "research", Origin.RESEARCH)
    book.start_walk("sync-lists", "run-1", "explorer")
    flag = JourneyOp.parse({"op": "update", "id": "sync-lists", "needs_account": True})
    assert flag is not None
    book.apply(flag, "explorer", Origin.EXPLORER)
    assert book.journeys[0].status is Status.OUT_OF_SCOPE
    book.set_status("sync-lists", Status.BLOCKED, "sign-in wall", "explorer")
    book.reset_walks("journey", everything=True)       # a full re-walk
    assert book.journeys[0].status is Status.OUT_OF_SCOPE
    assert book.next_to_walk() is None


def update(journey_id: str, **more: object) -> JourneyOp:
    op = JourneyOp.parse({"op": "update", "id": journey_id, **more})
    assert op is not None
    return op


def test_what_the_walk_saw_in_the_app_outranks_later_research(book: Book) -> None:
    book.apply(add("Change the theme", steps=["Open Settings", "Pick Dark"]),
               "research", Origin.RESEARCH)
    book.apply(update("change-the-theme", steps=["Tap 'Theme'", "Pick 'Dark'"],
                      needs_first="'Match system theme' has to be off",
                      reason="Dark is disabled until 'Match system theme' is off"),
               "explorer", Origin.EXPLORER)
    corrected = book.journeys[0]
    assert corrected.needs_first == "'Match system theme' has to be off"
    assert corrected.app_note == "Dark is disabled until 'Match system theme' is off"

    # a later search read a web page that says otherwise, and found one more source
    event = book.apply(update("change-the-theme", steps=["Open Settings", "Pick Dark"],
                              needs_first="", goal="Read at night", importance=0.9,
                              needs_account=True, sources=["https://help.demo.org/theme"]),
                       "research", Origin.RESEARCH, sighting="r3:help")
    after = book.journeys[0]
    assert after.steps == ("Tap 'Theme'", "Pick 'Dark'")          # the app's version stays
    assert (after.goal, after.needs_account, after.status) == ("", False, Status.PROPOSED)
    assert after.importance == 0.9                                # ranking may still change
    assert [e.source for e in after.evidence] == ["https://help.demo.org/theme"]
    assert after.seen_by == ("r3:help",)
    assert event is not None
    assert "steps" not in event.data["fields"]


def test_a_journey_the_walk_corrected_cannot_be_removed_by_research(book: Book) -> None:
    book.apply(add("Hide a feed card"), "research", Origin.RESEARCH)
    book.apply(update("hide-a-feed-card", steps=["Tap the card's menu", "Tap 'Hide module'"],
                      reason="the option is on the card itself"), "explorer", Origin.EXPLORER)
    gone = JourneyOp.parse({"op": "remove", "id": "hide-a-feed-card", "reason": "duplicate"})
    assert gone is not None
    assert book.apply(gone, "consolidate", Origin.RESEARCH) is None
    assert book.apply(gone, "explorer", Origin.EXPLORER) is not None      # the walk still may


def test_research_cannot_reword_a_journey_that_was_walked_to_its_result(book: Book) -> None:
    book.apply(add("Search and read", steps=["Tap 'Search'", "Open a result"]),
               "research", Origin.RESEARCH)
    book.set_status("search-and-read", Status.COMPLETED, "article shown", "explorer")
    book.apply(update("search-and-read", steps=["Use the magnifier"]), "research", Origin.RESEARCH)
    assert book.journeys[0].steps == ("Tap 'Search'", "Open a result")


def test_an_update_that_changes_nothing_about_the_journey_leaves_no_app_note(book: Book) -> None:
    book.apply(add("Search and read", importance=0.5), "research", Origin.RESEARCH)
    book.apply(update("search-and-read", importance=0.8, reason="central"),
               "explorer", Origin.EXPLORER)
    assert book.journeys[0].app_note == ""


def test_walking_everything_again_drops_old_screenshots_but_keeps_what_the_app_showed(
        book: Book) -> None:
    book.apply(add("Change the theme"), "research", Origin.RESEARCH)
    book.apply(update("change-the-theme", steps=["Tap 'Theme'"], reason="it is called Theme"),
               "explorer", Origin.EXPLORER)
    book.start_walk("change-the-theme", "run-1", "explorer")
    book.add_shot("change-the-theme", "shots/0001.png", "Article", "tap Aa", "", "explorer")
    book.set_status("change-the-theme", Status.COMPLETED, "dark theme on", "explorer", "run-1")

    assert book.reset_walks("journey", everything=True) == 1
    j = book.journeys[0]
    assert (j.status, j.shots, j.run_id, j.outcome) == (Status.PROPOSED, (), "", "")
    assert (j.steps, j.app_note) == (("Tap 'Theme'",), "it is called Theme")


def test_a_walk_that_stops_short_keeps_its_reason_and_note_until_it_is_walked_again(
        book: Book) -> None:
    book.apply(add("Plan a trip"), "research", Origin.RESEARCH)
    event = book.set_status("plan-a-trip", Status.PARTIAL, "no route", "explorer", "r1",
                            "precondition", "trip planning is only offered in some regions")
    assert event is not None
    assert event.data["stop_note"] == "trip planning is only offered in some regions"
    walked = book.get("plan-a-trip")
    assert walked is not None
    assert (walked.stopped_by, walked.stop_note) == (
        "precondition", "trip planning is only offered in some regions")
    book.start_walk("plan-a-trip", "r2", "explorer")
    again = book.get("plan-a-trip")
    assert again is not None
    assert (again.stopped_by, again.stop_note) == ("", "")


def test_a_book_saved_before_stop_notes_existed_still_loads(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    store = BookStore(space, clock=FakeClock().now)
    book = store.open("demo", "android")
    book.apply(add("Plan a trip"), "research", Origin.RESEARCH)
    book.set_status("plan-a-trip", Status.BLOCKED, "off limits", "explorer", "r1", "guard")
    store.close()
    saved = json.loads(space.book.read_text())
    for journey in saved["journeys"]:
        journey.pop("stop_note")
    space.book.write_text(json.dumps(saved))
    loaded = BookStore(space, clock=FakeClock().now).open("demo", "android").get("plan-a-trip")
    assert loaded is not None
    assert (loaded.stopped_by, loaded.stop_note) == ("guard", "")


GATED = [{"kind": "region", "detail": "only where bike share runs"},
         {"kind": "paid_tier", "detail": "Pro plan"}]


def test_a_journeys_conditions_and_entry_point_survive_saving_and_reopening(
        tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    with BookStore(space, clock=FakeClock().now) as store:
        book = store.open("demo", "android")
        book.apply(add("See bikes on the map", conditions=GATED, entry_point="the map"),
                   "research", Origin.RESEARCH)
    journey = BookStore(space).open("demo", "android").journeys[0]
    assert [(c.kind, c.detail) for c in journey.conditions] == [
        ("region", "only where bike share runs"), ("paid_tier", "Pro plan")]
    assert journey.entry_point == "the map"


def test_a_book_saved_before_conditions_existed_still_opens(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    with BookStore(space, clock=FakeClock().now) as store:
        store.open("demo", "android").apply(add("Search and read"), "research",
                                            Origin.RESEARCH)
    saved = json.loads(space.book.read_text())
    for journey in saved["journeys"]:
        del journey["conditions"], journey["entry_point"]
    space.book.write_text(json.dumps(saved))
    old = BookStore(space).open("demo", "android").journeys[0]
    assert old.name == "Search and read"
    assert (old.conditions, old.entry_point) == ((), "")


def test_conditions_from_a_model_are_checked_and_bounded() -> None:
    op = add("See bikes on the map", conditions=[
        *GATED, GATED[0],                                  # the same one twice: kept once
        {"kind": "moon_phase", "detail": "full moon"},     # not a kind of condition
        {"kind": "hardware", "detail": "   "},             # no words
        {"kind": "feature_flag"}, "region: anywhere",
        *({"kind": "platform", "detail": f"version {n}"} for n in range(9))])
    assert [c.kind for c in op.conditions[:2]] == ["region", "paid_tier"]
    assert len(op.conditions) == 6
    assert all(c.detail for c in op.conditions)
    assert add("Search and read", conditions="region: EU").conditions == ()


def test_conditions_the_walk_corrects_are_kept_as_what_the_app_showed(book: Book) -> None:
    book.apply(add("See bikes on the map", conditions=GATED), "research", Origin.RESEARCH)
    book.apply(update("see-bikes-on-the-map", conditions=[GATED[0]],
                      reason="the app sells no Pro plan; only the region matters"),
               "explorer", Origin.EXPLORER)
    journey = book.journeys[0]
    assert [c.kind for c in journey.conditions] == ["region"]
    assert journey.app_note.startswith("the app sells no Pro plan")
    book.apply(update("see-bikes-on-the-map", conditions=GATED, reason="a help page"),
               "research", Origin.RESEARCH)                # the app outranks the web
    assert [c.kind for c in book.journeys[0].conditions] == ["region"]

"""Scoring journey against an answer key a person wrote."""

import json
from pathlib import Path
from typing import Any

from journey.cli import main
from journey.score import (
    add_missed,
    answer,
    init_key,
    lines,
    questions,
    read_key,
    score,
    second_looks,
    shown_of,
)


def book(*journeys: tuple[str, str]) -> dict[str, Any]:
    return {"journeys": [{"id": i, "name": i.replace("-", " "), "status": s}
                         for i, s in journeys]}


BOOK = book(("search", "completed"), ("save", "completed"), ("gallery", "unverified"),
            ("game", "blocked"), ("year-review", "not_found"), ("watchlist", "out_of_scope"))


def test_the_key_lists_every_journey_with_nothing_decided(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    assert init_key(path, BOOK) == (6, 6)
    key = read_key(path)
    assert key is not None
    assert key["journeys"]["search"] == {"name": "search", "real": None, "status": "completed",
                                         "shown_run": "",
                                         "shown": None}
    assert "shown" not in key["journeys"]["game"]            # not called done: nothing to judge
    assert key["missed"] == []


def test_extending_the_key_keeps_what_a_person_decided(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    init_key(path, BOOK)
    key = read_key(path)
    assert key is not None
    key["journeys"]["search"]["real"] = True
    path.write_text(json.dumps(key))
    assert init_key(path, book(("search", "completed"), ("new-one", "proposed"))) == (7, 1)
    again = read_key(path)
    assert again is not None
    assert again["journeys"]["search"]["real"] is True


def judged() -> dict[str, Any]:
    return {"journeys": {
        "search": {"name": "Search", "real": True, "shown": True},        # agreed
        "save": {"name": "Save", "real": True, "shown": False},           # confirmed wrongly
        "gallery": {"name": "Gallery", "real": True, "shown": True},      # rejected wrongly
        "game": {"name": "Game", "real": True},
        "year-review": {"name": "Year in review", "real": False},
        "watchlist": {"name": "Watchlist", "real": True},                 # needs sign-in
    }, "missed": ["Listen to an article", " "]}


def test_precision_recall_and_the_second_look_are_counted() -> None:
    s = score(judged(), BOOK)
    assert (s.judged, s.real) == (5, 4)                     # the sign-in journey is not counted
    assert s.precision == 0.8
    assert s.missed_names == ["Listen to an article"]
    assert s.recall == 0.8                                  # 4 found of 5 real
    assert (s.checks, s.agreed) == (3, 1)
    assert (s.shown_but_rejected, s.not_shown_but_confirmed) == (1, 1)
    assert s.not_real == ["Year in review"]
    assert s.to_judge == 0


def test_nothing_undecided_is_guessed() -> None:
    s = score({"journeys": {"search": {"name": "Search", "real": None, "shown": None}}}, BOOK)
    assert (s.judged, s.checks, s.to_judge) == (0, 0, 2)
    assert s.precision is None
    assert s.recall is None


def test_the_command_writes_the_key_then_scores_it(tmp_path: Path, capsys: Any,
                                                   monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = tmp_path / "apps" / "wikipedia" / "android"
    space.mkdir(parents=True)
    (space / "book.json").write_text(json.dumps(BOOK))
    assert main(["score", "wikipedia"]) == 2                # no key yet: says how to start
    assert main(["score", "wikipedia", "--init"]) == 0
    (space / "answer_key.json").write_text(json.dumps(judged()))
    assert main(["score", "wikipedia", "--json"]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed[printed.index("{"):])["precision"] == 0.8


def test_the_second_look_is_judged_by_its_own_decision_even_when_a_person_overruled_it() -> None:
    """A person marked the journey completed; the check had said "not shown"."""
    events = [{"actor": "verifier", "kind": "status", "journey_id": "search",
               "data": {"status": "unverified", "check": True}},
              {"actor": "person", "kind": "status", "journey_id": "search",
               "data": {"status": "completed", "check": True}}]
    key = {"journeys": {"search": {"name": "Search", "real": True, "shown": True}}}
    s = score(key, BOOK, second_looks(events))
    assert (s.checks, s.agreed, s.shown_but_rejected) == (1, 0, 1)


# ---- filling the key one question at a time -------------------------------------------------
def test_the_open_questions_are_the_answers_still_null(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    init_key(path, BOOK)
    key = read_key(path)
    assert key is not None
    asked = [(q.journey_id, q.field) for q in questions(key, BOOK)]
    assert asked == [("search", "real"), ("search", "shown"), ("save", "real"),
                     ("save", "shown"), ("gallery", "real"), ("gallery", "shown"),
                     ("game", "real"), ("year-review", "real")]     # never the out-of-scope one
    first = questions(key, BOOK)[0]
    answer(path, first, True)
    again = read_key(path)
    assert again is not None
    assert again["journeys"]["search"]["real"] is True
    assert (first.journey_id, first.field) not in [
        (q.journey_id, q.field) for q in questions(again, BOOK)]
    add_missed(path, "  Read  offline ")
    add_missed(path, "Read offline")                         # the same name twice: once
    add_missed(path, "")
    assert (read_key(path) or {})["missed"] == ["Read offline"]


def answers(*replies: str) -> Any:
    """What a person types, one reply per question; then the terminal is closed."""
    waiting = list(replies)

    def reply(prompt: str) -> str:
        if not waiting:
            raise EOFError
        return waiting.pop(0)

    return reply


def test_fill_asks_saves_each_answer_and_never_answers_for_the_person(
        tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = tmp_path / "apps" / "wikipedia" / "android"
    space.mkdir(parents=True)
    (space / "book.json").write_text(json.dumps(BOOK))
    monkeypatch.setattr("builtins.input", answers("y", "n", "", "what?", "q"))
    assert main(["score", "wikipedia", "--fill"]) == 0       # no key yet: --fill starts one
    key = read_key(space / "answer_key.json")
    assert key is not None
    assert key["journeys"]["search"] == {"name": "search", "real": True, "status": "completed",
                                         "shown": False, "shown_run": ""}
    assert key["journeys"]["save"]["real"] is None           # skipped: left open
    assert key["journeys"]["save"]["shown"] is None          # not an answer: left open
    assert key["journeys"]["gallery"]["real"] is None        # stopped before it
    out = capsys.readouterr().out
    assert "8 answers are open" in out
    assert "2 answered, 6 still open" in out
    assert "page: http://127.0.0.1:8787/#journey/search" in out
    assert "precision: 100% (1 of 1 journeys found are real)" in out   # the score follows
    # the rest, then a journey that was missed; closing the terminal ends it cleanly
    monkeypatch.setattr("builtins.input", answers(*["y"] * 6, "Read offline", ""))
    assert main(["score", "wikipedia", "--fill"]) == 0
    done = read_key(space / "answer_key.json")
    assert done is not None
    assert questions(done, BOOK) == []
    assert done["missed"] == ["Read offline"]
    monkeypatch.setattr("builtins.input", answers())
    assert main(["score", "wikipedia", "--fill"]) == 0       # nothing open: nothing asked
    assert "0 answers are open" in capsys.readouterr().out


def test_a_journey_that_no_longer_claims_a_result_is_not_asked_about_its_screenshots(
        tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    init_key(path, BOOK)                                 # "search" was completed: has "shown"
    later = book(("search", "blocked"), ("save", "completed"))
    key = read_key(path)
    assert key is not None
    asked = [(q.journey_id, q.field) for q in questions(key, later)]
    assert ("search", "real") in asked
    assert ("search", "shown") not in asked
    assert ("save", "shown") in asked


def test_a_second_look_that_could_not_look_is_not_graded() -> None:
    events = [{"actor": "verifier", "kind": "status", "journey_id": "search",
               "data": {"status": "unverified", "check": "not checked: plan limit"}},
              {"actor": "verifier", "kind": "status", "journey_id": "gallery",
               "data": {"status": "unverified", "check": "the result is not on screen"}}]
    looks = second_looks(events)
    assert looks == {"search": None, "gallery": False}
    key = {"journeys": {"search": {"name": "Search", "real": True, "shown": True},
                        "gallery": {"name": "Gallery", "real": True, "shown": True}}}
    s = score(key, book(("search", "unverified"), ("gallery", "unverified")), looks)
    assert (s.checks, s.shown_but_rejected) == (1, 1)    # only the one it really looked at


def test_a_shown_answer_is_graded_only_against_the_walk_it_was_about(tmp_path: Path) -> None:
    """The person judged one walk's screenshots; the journey was walked again since. Their
    answer says nothing about the new walk, so it is asked again and not graded."""
    path = tmp_path / "answer_key.json"
    walked = {"journeys": [{"id": "search", "name": "Search", "status": "completed",
                            "run_id": "run-1"}]}
    init_key(path, walked)
    for question in questions(read_key(path) or {}, walked):
        answer(path, question, True)
    key = read_key(path)
    assert key is not None
    assert key["journeys"]["search"]["shown_run"] == "run-1"
    looks = {"search": True}
    assert (score(key, walked, looks).checks, questions(key, walked)) == (1, [])
    again = {"journeys": [{**walked["journeys"][0], "run_id": "run-2"}]}
    s = score(key, again, looks)
    assert (s.checks, s.to_judge) == (0, 1)
    assert [(q.field, q.run_id) for q in questions(key, again)] == [("shown", "run-2")]
    # an answer from before answers named their walk is about no known walk
    del key["journeys"]["search"]["shown_run"]
    assert score(key, walked, looks).checks == 0


def test_a_journey_the_second_look_never_looked_at_is_not_graded() -> None:
    key = {"journeys": {"search": {"name": "Search", "real": True, "shown": True}}}
    assert score(key, BOOK, {}).checks == 0              # completed, with no second look


def test_fill_does_not_show_the_second_looks_verdict_before_asking(
        tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = tmp_path / "apps" / "wikipedia" / "android"
    space.mkdir(parents=True)
    checked = {"journeys": [{"id": "search", "name": "Search", "status": "completed",
                             "check": "the article is open"}]}
    (space / "book.json").write_text(json.dumps(checked))
    monkeypatch.setattr("builtins.input", answers("q"))
    assert main(["score", "wikipedia", "--fill"]) == 0
    assert "the article is open" not in capsys.readouterr().out


def test_the_second_look_is_read_as_the_journey_list_really_writes_it() -> None:
    """The list marks a second look with "check": true and gives its reason as the outcome
    (Book.set_verdict). One that could not look ("not checked: ...") is no decision."""
    events = [{"actor": "verifier", "kind": "status", "journey_id": "search",
               "data": {"status": "unverified", "outcome": "not checked: plan limit",
                        "check": True}},
              {"actor": "verifier", "kind": "status", "journey_id": "gallery",
               "data": {"status": "unverified", "outcome": "the result is not on screen",
                        "check": True}},
              {"actor": "verifier", "kind": "status", "journey_id": "save",
               "data": {"status": "completed", "outcome": "the list shows it", "check": True}}]
    assert second_looks(events) == {"search": None, "gallery": False, "save": True}


def test_only_true_and_false_are_answers() -> None:
    """A person who writes "no" in the key has not written false: it is not read as true
    (nor as anything). It counts as not answered, and is asked for again."""
    key = {"journeys": {"a": {"name": "A", "real": "no", "shown": None},
                        "b": {"name": "B", "real": "", "shown": True},
                        "c": {"name": "C", "real": True, "shown": True}}}
    listed = book(("a", "completed"), ("b", "completed"), ("c", "completed"), ("d", "proposed"))
    s = score(key, listed)
    assert (s.judged, s.real, s.to_judge) == (1, 1, 3)       # a.real, a.shown, b.real
    assert s.not_in_key == 1                                 # d is on the list, not in the key
    assert any("not in the answer key yet" in line for line in lines(s))
    assert [(q.journey_id, q.field) for q in questions(key, listed)] == [
        ("a", "real"), ("a", "shown"), ("b", "real")]


def test_an_answer_typed_at_the_missed_prompt_is_not_a_journeys_name(
        tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = tmp_path / "apps" / "wikipedia" / "android"
    space.mkdir(parents=True)
    (space / "book.json").write_text(json.dumps(book(("search", "blocked"))))
    replies = iter(["y", "y", "Read offline", "n", "never asked"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
    assert main(["score", "wikipedia", "--fill"]) == 0
    assert (read_key(space / "answer_key.json") or {})["missed"] == ["Read offline"]


def test_a_hand_filled_shown_answer_is_about_the_last_walk(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    book = {"journeys": [{"id": "s", "name": "s", "status": "completed", "run_id": "run-7"}]}
    init_key(path, book)
    key = read_key(path)
    assert key is not None
    key["journeys"]["s"]["shown"] = True                     # a person fills it in by hand
    path.write_text(json.dumps(key), encoding="utf-8")
    entry = read_key(path)["journeys"]["s"]                  # type: ignore[index]
    assert shown_of(entry, "run-7") is True
    # walked again: the hand answer is about run-7, and is not taken for run-8
    init_key(path, {"journeys": [{**book["journeys"][0], "run_id": "run-8"}]})
    entry = read_key(path)["journeys"]["s"]                  # type: ignore[index]
    assert shown_of(entry, "run-8") is None


def test_an_old_decided_answer_with_no_walk_recorded_is_not_tied_to_todays_walk(
        tmp_path: Path) -> None:
    """A key filled in before answers named their walk: "shown" is decided, and nothing
    says which walk it was about. `--init` and `--fill` must not say it is today's."""
    path = tmp_path / "answer_key.json"
    old = {"schema": 1, "how_to": "fill in every null", "missed": [], "journeys": {
        "search": {"name": "Search", "real": True, "shown": True, "status": "completed"},
        "saved": {"name": "Saved", "real": True, "shown": False, "status": "completed"},
        "open": {"name": "Open", "real": None, "shown": None, "status": "completed"},
        "feed": {"name": "Feed", "real": True, "status": "blocked"}}}
    path.write_text(json.dumps(old), encoding="utf-8")
    listed = {"journeys": [
        {"id": "search", "name": "Search", "status": "completed", "run_id": "run-9"},
        {"id": "saved", "name": "Saved", "status": "completed", "run_id": "run-9"},
        {"id": "open", "name": "Open", "status": "completed", "run_id": "run-9"},
        {"id": "feed", "name": "Feed", "status": "blocked", "run_id": "run-9"}]}
    assert score(old, listed).checks == 0                    # about no known walk: unscored
    assert init_key(path, listed) == (4, 0)
    key = read_key(path)
    assert key is not None
    entries = key["journeys"]
    assert "shown_run" not in entries["search"]              # decided: still about no walk
    assert "shown_run" not in entries["saved"]
    assert (entries["search"]["shown"], entries["saved"]["shown"]) == (True, False)
    assert entries["open"]["shown_run"] == "run-9"           # undecided: follows the newest
    after = score(key, listed)
    assert after.checks == 0                                 # still not scored by guess
    assert [(q.journey_id, q.field) for q in questions(key, listed)] == [
        ("search", "shown"), ("saved", "shown"), ("open", "real"), ("open", "shown")]
    # asked again and answered: now it is about run-9, and counts
    answer(path, next(q for q in questions(key, listed) if q.journey_id == "search"), True)
    key = read_key(path)
    assert key is not None
    assert key["journeys"]["search"]["shown_run"] == "run-9"
    assert score(key, listed).checks == 1

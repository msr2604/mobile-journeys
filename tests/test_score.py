"""Scoring journey against an answer key a person wrote."""

import json
from pathlib import Path
from typing import Any

from journey.cli import main
from journey.score import init_key, read_key, score, second_looks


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

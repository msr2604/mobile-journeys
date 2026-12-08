"""The module contract, the list of modules, the localization module, and the guard a walk
in another language is held to."""

import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from a11y_lens import modules
from a11y_lens.layout.module import pushed_off
from a11y_lens.module import (
    CHECK,
    PASSES,
    Module,
    Result,
    Shot,
    Step,
    Tools,
    Walked,
)
from journey_core.errors import ConfigError
from journey_core.llm import Request
from journey_core.platform import ANDROID
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, FakeLLM, el
from journey_core.workspace import RunSpace
from journey_walker.explore import Recorder, missing_from
from journey_walker.safety.identity import SCREEN_ONLY, identity, receiver

from journey import builder
from journey.builder.steps import from_steps

APP = "com.example"
# a screen's frame, as an Android app's own ids tell it
frame_of, own_ids, same_frame = ANDROID.frame_of, ANDROID.own_ids, ANDROID.same_frame


def screen(*elements: Element) -> Observation:
    return Observation(png=PNG, elements=elements, foreground=APP, size=(1080, 2400))


def step(obs: Observation, name: str = "Home", **more: Any) -> Step:
    return Step(name=name, screen=obs, picture=lambda: PNG, **more)


def quiet(seen: list[Request] | None = None, findings: list[dict[str, Any]] | None = None
          ) -> FakeLLM:
    def answer(request: Request) -> dict[str, Any]:
        if seen is not None:
            seen.append(request)
        return {"findings": findings or [], "summary": "reviewed"}

    return FakeLLM(answer, cost_usd=0.02)


# ---- the contract ---------------------------------------------------------------------------














def test_a_shot_only_module_is_refused_by_the_builder_not_run_blind() -> None:
    only_shots = Module("s", "S", "a", "w", judge_shot=lambda tools, shot: Result(PASSES, "ok"))
    assert builder.judge_shot(only_shots, Tools(None), Shot(PNG)).verdict == PASSES
    walks_only = Module("w", "W", "a", "w", judge=lambda tools, walked: Result(PASSES, "ok"))
    with pytest.raises(ConfigError, match="cannot judge a single screenshot"):
        builder.judge_shot(walks_only, Tools(None), Shot(PNG))


# ---- localization ---------------------------------------------------------------------------








def test_localization_is_not_on_the_accessibility_scorecard() -> None:
    assert "localization" not in modules.rules()
    assert modules.find("localization").rules == {}
    filed = {"journeys": {"a": {"name": "A", "results": {"localization:fr": {
        "module": "localization", "verdict": "fails",
        "findings": [{"kind": "untranslated", "severity": "serious", "detail": "Home"}]}}}}}
    card = builder.scorecard(filed, modules.rules())
    assert "localization" not in card.checks_run          # not a check of the WCAG card


# ---- the guard for a walk in another language ---------------------------------------------------
def french_home() -> Observation:
    return screen(
        el(0, "Rechercher", resource_id=f"{APP}:id/search", bounds=(40, 200, 1040, 340)),
        el(1, "Supprimer le compte", resource_id=f"{APP}:id/delete_account",
           bounds=(40, 400, 1040, 540)),
        el(2, "Sans identifiant", bounds=(40, 600, 1040, 740)),
        el(3, "OK", resource_id="android:id/button1", bounds=(40, 800, 1040, 940)),
        el(4, "", cls="android.widget.EditText", clickable=False, editable=True,
           resource_id=f"{APP}:id/field", bounds=(40, 1000, 1040, 1140)),
        el(5, "", cls="android.widget.EditText", clickable=False, editable=True,
           resource_id=f"{APP}:id/search_field", bounds=(40, 1200, 1040, 1340)))


def test_a_control_is_named_by_its_own_id_and_never_by_one_every_app_shares() -> None:
    obs = french_home()

    def at(index: int) -> str:
        return identity(obs, *obs.elements[index].center)

    assert at(0) == f"{APP}:id/search"                       # whatever it is called
    assert at(3) == ""                                       # every dialog's yes shares this id
    row = el(0, "", cls="android.widget.LinearLayout", resource_id=f"{APP}:id/row",
             bounds=(0, 200, 1080, 400))
    title = el(1, "Jupiter", clickable=False, resource_id=f"{APP}:id/title",
               bounds=(40, 220, 600, 300))
    listed = screen(row, title)
    assert receiver(listed, *title.center) == row            # the row takes the tap
    assert identity(listed, *title.center) == f"{APP}:id/row"


def results_screen(first: str, second: str, extra: str = "") -> Observation:
    """A list with an id whose rows have none, a titled row, and two bare buttons."""
    rows = [el(0, "", cls="android.view.ViewGroup", clickable=False,
               resource_id=f"{APP}:id/results", bounds=(0, 200, 1080, 1000)),
            el(1, first, cls="android.view.View", in_list=True, bounds=(0, 200, 1080, 400)),
            el(2, second, cls="android.view.View", in_list=True, bounds=(0, 400, 1080, 600)),
            el(3, "", cls="android.view.View", bounds=(0, 1100, 1080, 1300)),
            el(4, "Section", clickable=False, resource_id=f"{APP}:id/toc_text",
               bounds=(40, 1120, 600, 1280)),
            el(5, "", cls="android.view.ViewGroup", clickable=False,
               resource_id=f"{APP}:id/bar", bounds=(0, 1400, 1080, 1600)),
            el(6, "One", cls="android.widget.Button", bounds=(0, 1400, 500, 1600)),
            el(7, "Two", cls="android.widget.Button", bounds=(540, 1400, 1080, 1600))]
    if extra:
        rows.append(el(8, extra, cls="android.widget.Button", bounds=(0, 1700, 1080, 1900)))
    return screen(*rows)


def test_a_control_with_no_id_is_known_by_where_it_sits_not_by_its_words() -> None:
    plain = results_screen("Jupiter", "Jupiter (god)")
    french = results_screen("Saturne", "Saturne (dieu)", extra="Supprimer")

    def at(obs: Observation, index: int) -> str:
        return identity(obs, *obs.elements[index].center)

    kind = frame_of(plain.elements)
    assert at(plain, 1) == f"{kind}|{APP}:id/results>View>row"   # a row of that list, there
    assert at(plain, 1) == at(french, 2)                     # any row of it, whatever it says
    assert at(plain, 3) == f"{APP}:id/toc_text@"             # a control around a text with an id
    assert (at(plain, 6), at(plain, 7)) == (f"{kind}|{APP}:id/bar>Button>0",
                                            f"{kind}|{APP}:id/bar>Button>1")
    # sits in nothing with an id: named by its screen alone, and found again only by its
    # words too (journey_walker.explore.replay: `locate`)
    assert at(french, 8) == f"{frame_of(french.elements)}|{SCREEN_ONLY}>Button>2"
    assert at(french, 6) == at(plain, 6)                     # the same place, other words




def dialog(question: str, yes: str, no: str = "Cancel") -> Observation:
    """A dialog as the support library draws it: its buttons carry the system's shared ids
    and sit in a panel with an id of the app's own."""
    return screen(
        el(0, question, clickable=False, resource_id="android:id/message",
           bounds=(100, 900, 980, 1100)),
        el(1, "", cls="android.widget.ScrollView", clickable=False,
           resource_id=f"{APP}:id/buttonPanel", bounds=(100, 1100, 980, 1300)),
        el(2, no, resource_id="android:id/button2", bounds=(400, 1120, 680, 1280)),
        el(3, yes, resource_id="android:id/button1", bounds=(700, 1120, 960, 1280)))


def test_a_dialogs_buttons_are_never_named() -> None:
    """Every dialog's yes-button has the same shared id, in the same panel: a walk that
    follows another must never take one dialog's OK for another's."""
    plain = dialog("Discard this draft?", "OK")
    french = dialog("Publier vos modifications ?", "Oui", "Annuler")
    for obs in (plain, french):
        assert identity(obs, *obs.elements[3].center) == ""
        assert identity(obs, *obs.elements[2].center) == ""


def test_a_control_with_no_id_is_named_on_its_own_kind_of_screen_only() -> None:
    def page(extra_id: str, *labels: str) -> Observation:
        return screen(
            el(0, "", cls="android.view.ViewGroup", clickable=False,
               resource_id=f"{APP}:id/nav_host", bounds=(0, 0, 1080, 2400)),
            el(1, "", clickable=False, resource_id=extra_id, bounds=(0, 0, 10, 10)),
            *(el(2 + i, label, cls="android.view.View",
                 bounds=(0, 300 + 200 * i, 1080, 480 + 200 * i))
              for i, label in enumerate(labels)))

    home = page(f"{APP}:id/home_marker", "Recherche", "Enregistrés")
    settings = page(f"{APP}:id/settings_marker", "Thème", "Supprimer toutes les données")
    second = identity(home, *home.elements[3].center)        # the second plain view, on Home
    assert second
    assert second != identity(settings, *settings.elements[3].center)   # not the one on Settings


# ---- what the review found wrong, and must stay right ------------------------------------------










# ---- the frame of a screen: the app's own ids, without what a web page in it shows ---------------
def article(*web_ids: str, drawer: bool = False) -> list[Element]:
    """An app screen holding a web page: the app's own bar, then the page's own elements."""
    own = [el(0, "Back", resource_id=f"{APP}:id/back"), el(1, "Find", resource_id=f"{APP}:id/find"),
           el(2, "", cls="android.webkit.WebView", clickable=False, resource_id=f"{APP}:id/page")]
    page = [el(10 + i, name, cls="android.view.View", clickable=False, resource_id=name)
            for i, name in enumerate(web_ids)]
    side = [el(50, "Contents", clickable=False, resource_id=f"{APP}:id/toc_list"),
            el(51, "History", resource_id=f"{APP}:id/toc_item")] if drawer else []
    return [*own, *page, *side]






def test_a_control_the_journey_used_that_the_largest_text_pushed_off_is_a_place_to_look() -> None:
    save = el(1, "Save", resource_id="com.example:id/save")
    plain = el(2, "More")                                    # no id of its own
    before = screen(el(0, "Title", clickable=False, resource_id="com.example:id/title"),
                    save, plain)
    grown = screen(el(0, "Title", clickable=False, resource_id="com.example:id/title"),
                   el(1, "More"))                            # "Save" no longer fits
    same = screen(el(0, "Sauvegarder", resource_id="com.example:id/save"))   # other words
    assert missing_from(before, 1, grown) == "Save"
    assert missing_from(before, 1, same) == ""               # found by its id, not its words
    # a control named only by its place cannot be found again for certain: nothing is said
    assert missing_from(before, 2, screen(el(0, "Title", clickable=False))) == ""
    assert missing_from(before, 9, grown) == ""              # the move used no control

    walked = Walked(id="j", name="J", walk="large-text", ended="completed", steps=(
        step(grown, "Article", missing="Save"), step(grown, "Article")))
    found = pushed_off(walked)
    assert [(f.kind, f.severity, f.where) for f in found] == [("pushed_off", "minor", "Article")]
    assert '"Save", which this step uses, is not on the screen' in found[0].detail




def test_dark_pictures_that_are_light_are_not_judged_as_dark(tmp_path: Path) -> None:
    """An app with a theme of its own stays light when the phone goes dark. The theme is
    measured from the pictures kept as "dark", so colours says "not checked" for them."""
    image = pytest.importorskip("PIL.Image")

    def flat(shade: int) -> bytes:
        out = io.BytesIO()
        image.new("RGB", (48, 96), (shade, shade, shade)).save(out, format="PNG")
        return out.getvalue()

    for shade, shown in ((245, "light"), (18, "dark")):
        run = RunSpace(tmp_path / f"run-{shade}")
        (run.root / "shots").mkdir(parents=True)
        recorder = Recorder(run)
        home = screen(el(0, "Search", resource_id="com.example:id/search"),
                      el(1, "Menu", resource_id="com.example:id/menu"))
        frame = frame_of(home.elements)
        tree = recorder.save_tree(1, home)
        dark = recorder.save_variant(1, "dark", replace(home, png=flat(shade)), True, frame)
        steps = [{"journey_id": "a", "screen": "Home", "tree": tree, "shot": "", "done": True,
                  "kind": "tap", "target": 0, "variants": {"dark": dark}}]
        run.steps.write_text(json.dumps(steps[0]) + "\n")
        found = from_steps(run, "dark", {"id": "a"}, {"status": "completed"}, steps,
                           variant="dark")
        assert (found.walked.theme, found.walked.theme_seen) == ("dark", shown)
        assert found.walked.wrong_theme == ("light" if shown == "light" else "")


def test_in_a_dark_walk_a_screen_that_stayed_light_is_not_judged_as_dark(tmp_path: Path) -> None:
    """Most screens went dark, but a welcome screen is light in every theme: it has no
    dark picture, and judging its light one again would file the light findings twice."""
    image = pytest.importorskip("PIL.Image")

    def flat(shade: int) -> bytes:
        out = io.BytesIO()
        image.new("RGB", (48, 96), (shade, shade, shade)).save(out, format="PNG")
        return out.getvalue()

    run = RunSpace(tmp_path / "run")
    (run.root / "shots").mkdir(parents=True)
    recorder = Recorder(run)
    steps = []
    for n, (name, shade) in enumerate((("Welcome", 245), ("Home", 18), ("Search", 18)), 1):
        shown = screen(el(0, name, resource_id=f"com.example:id/{name.lower()}"),
                       el(1, "Menu", resource_id="com.example:id/menu"))
        tree = recorder.save_tree(n, shown)
        dark = recorder.save_variant(n, "dark", replace(shown, png=flat(shade)), True,
                                     frame_of(shown.elements))
        steps.append({"journey_id": "a", "screen": name, "tree": tree, "shot": "",
                      "done": True, "kind": "tap", "target": 0, "variants": {"dark": dark}})
    run.steps.write_text("".join(json.dumps(s) + "\n" for s in steps))
    found = from_steps(run, "dark", {"id": "a"}, {"status": "completed"}, steps,
                       variant="dark")
    assert found.walked.theme_seen == "dark"
    assert [s.picture is not None for s in found.walked.steps] == [False, True, True]


def test_every_watched_step_keeps_what_its_watch_found(tmp_path: Path) -> None:
    """A screen of one kind is watched again later: a message that came and went is of
    that moment, so a later watch is not shadowed by the first. The same finding seen on
    two steps of a journey is one finding."""
    run = RunSpace(tmp_path / "run")
    (run.root / "shots").mkdir(parents=True)
    recorder = Recorder(run)
    home = screen(el(0, "Search", resource_id="com.example:id/search"),
                  el(1, "Menu", resource_id="com.example:id/menu"))
    tree = recorder.save_tree(1, home)
    gone = {"kind": "vanishing_message", "detail": "\"Undo\" was shown for 6 s"}
    probes = [recorder.save_probe(1, {"motion": {"findings": []}}),
              recorder.save_probe(2, {"motion": {"findings": [gone]}}),
              recorder.save_probe(3, {"motion": {"findings": [gone]}})]
    steps = [{"journey_id": "a", "screen": name, "tree": tree, "shot": "", "done": True,
              "kind": "tap", "target": 0, "probe": probe}
             for name, probe in zip(("Home", "Home after saving", "Home again"), probes,
                                    strict=True)]
    run.steps.write_text("".join(json.dumps(s) + "\n" for s in steps))
    found = from_steps(run, "motion", {"id": "a"}, {"status": "completed"}, steps,
                       variant="motion")
    motion = modules.find("motion")
    assert motion.judge is not None
    result = motion.judge(Tools(None), found.walked)
    assert [(f.kind, f.where) for f in result.findings] == [
        ("vanishing_message", "Home after saving")]
    assert result.verdict == CHECK






def test_a_row_under_two_panels_of_one_size_has_one_name_whichever_is_on_top() -> None:
    """A results panel and a history panel of the same size, one laid over the other, in
    an order that changes between looks: the row has the same name either way."""
    def panel(index: int, name: str) -> Element:
        return el(index, "", cls="android.widget.FrameLayout", clickable=False,
                  resource_id=f"{APP}:id/{name}", bounds=(0, 300, 1080, 1500))

    row = el(5, "Jupiter", cls="android.view.View", in_list=True, bounds=(0, 300, 1080, 500))
    marks = [el(10 + i, "", clickable=False, resource_id=f"{APP}:id/m{i}", bounds=(0, 0, 9, 9))
             for i in range(8)]
    one = screen(panel(0, "history"), panel(1, "results"), row, *marks)
    other = screen(panel(0, "results"), panel(1, "history"), row, *marks)
    assert ">row" in identity(one, *row.center)
    assert identity(one, *row.center) == identity(other, *row.center)

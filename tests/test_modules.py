"""The module contract, the list of modules, the localization module, and the guard a walk
in another language is held to."""

import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from a11y_lens import modules
from a11y_lens.layout import LAYOUT
from a11y_lens.layout.module import pushed_off
from a11y_lens.localization import leftovers, maybe_keys, right_to_left, same_as
from a11y_lens.localization import review as review_language
from a11y_lens.module import (
    BLOCKS,
    CHECK,
    FAILS,
    HINT,
    LIGHT,
    MINOR,
    PASSES,
    SERIOUS,
    UNKNOWN,
    Finding,
    Module,
    Result,
    Shot,
    Step,
    Tools,
    Walked,
    cut_short,
    screens,
    stuck,
    unfinished,
    verdict_of,
)
from journey_core.errors import ConfigError
from journey_core.llm import Request
from journey_core.platform import ANDROID
from journey_core.screen import Element, Observation, kind_of, texts_of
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
def test_findings_add_up_to_one_verdict() -> None:
    def finding(severity: str) -> Finding:
        return Finding("k", severity, "Home", "d")

    assert verdict_of([]) == PASSES
    assert verdict_of([finding(HINT)]) == PASSES             # a place to look counts for nothing
    assert verdict_of([finding(MINOR), finding(HINT)]) == CHECK
    assert verdict_of([finding(MINOR), finding(SERIOUS)]) == FAILS
    assert verdict_of([finding(BLOCKS)]) == FAILS


def test_a_walk_that_never_got_to_an_end_says_nothing_about_the_app() -> None:
    def walked(ended: str, stopped_by: str = "", walk: str = "dark") -> Walked:
        return Walked("a", "A", ended=ended, stopped_by=stopped_by, walk=walk)

    assert walked("completed").finished
    assert walked("blocked").finished
    assert not walked("partial", "interrupted").finished
    assert not walked("partial", "out_of_moves").finished
    assert not walked("proposed").finished                   # never walked
    early = unfinished(walked("partial", "interrupted"))
    assert early is not None
    assert early.verdict == UNKNOWN
    assert unfinished(walked("blocked")) is None
    never = unfinished(walked("proposed", walk=LIGHT))       # the light walk too: never walked
    assert never is not None
    assert never.verdict == UNKNOWN
    assert unfinished(walked("blocked", walk=LIGHT)) is None     # the app stopped it: judged

    # a setting is to blame only where the light walk of the same journey got through
    def under(ended: str, stopped_by: str = "other", plain: str = "completed") -> Walked:
        return Walked("a", "A", ended=ended, stopped_by=stopped_by, walk="dark",
                      reference=Walked("a", "A", ended=plain) if plain else None)

    halted = stuck(under("blocked"), "dark_stuck")
    assert halted is not None
    assert (halted.kind, halted.severity) == ("dark_stuck", BLOCKS)
    assert stuck(under("completed"), "x") is None
    assert stuck(under("blocked", plain="blocked"), "x") is None    # blocked without it too
    assert stuck(under("blocked", plain=""), "x") is None           # nothing to compare with
    for reason in ("guard", "sign_in", "payment", "publishing", "missing_data"):
        assert stuck(under("blocked", reason), "x") is None, reason  # not about the setting
    assert stuck(walked("blocked", walk=LIGHT), "x") is None     # the light walk blocked: not ours


def test_each_kind_of_screen_of_a_walk_is_handed_over_once() -> None:
    home = screen(el(0, "Search", resource_id="a:id/search"))
    other_home = screen(el(0, "Recherche", resource_id="a:id/search"))     # same kind
    article = screen(el(0, "Save", resource_id="a:id/save"))
    walked = Walked("a", "A", steps=(step(home), step(other_home, "Home again"),
                                     step(article, "Article"),
                                     Step(name="No picture", screen=article)))
    assert [s.name for _, s in screens(walked)] == ["Home", "Article"]
    assert [s.name for _, s in screens(walked, pictures=False)] == ["Home", "Article"]
    bare = Walked("a", "A", steps=(Step(name="Old", picture=lambda: PNG),))
    assert [s.name for _, s in screens(bare)] == ["Old"]     # no elements: by its name
    assert screens(bare, pictures=False) == []


def test_every_module_follows_the_contract() -> None:
    assert len({m.key for m in modules.ALL}) == len(modules.ALL)
    for m in modules.ALL:
        assert m.judge is not None or m.judge_shot is not None, m.key
        assert m.walk in m.walks, m.key
        assert all((m.label, m.about, m.who)), m.key
        info = m.info()
        assert info["key"] == m.key
        assert isinstance(info["rules"], list)
        if m.view is not None or m.probe is not None:        # equipment is for its own walk
            assert m.walk != LIGHT, m.key


def test_every_module_answers_in_the_same_shape_on_the_same_input() -> None:
    """One walked journey, handed to every module: each gives back a Result."""
    home = screen(el(0, "Search", focusable=True, resource_id="a:id/search",
                     bounds=(40, 200, 1040, 400)))
    for m in modules.ALL:
        if m.judge is None:
            continue
        walk = m.walk + "fr" if m.walk.endswith("=") else m.walk
        walked = Walked("a", "A journey", goal="g", ended="completed", walk=walk,
                        options=modules.pick(f"{m.key}:fr" if m.walk.endswith("=") else m.key
                                             ).options,
                        steps=(step(home, kind="tap", target=0, action="tap Search",
                                    probed={"motion": {"findings": []}}),))
        answers = FakeLLM(lambda r: {"pick": 1, "sure": True, "trouble": "", "findings": [],
                                     "summary": "ok"})
        result = m.judge(Tools(answers), walked)
        assert isinstance(result, Result), m.key
        assert result.verdict == PASSES, (m.key, result.summary)
        assert set(result.to_dict()) == {"verdict", "summary", "findings", "facts", "cost_usd"}


def test_a_module_that_needs_a_model_says_so_when_given_none() -> None:
    with pytest.raises(RuntimeError, match="needs a model"):
        Tools(None).model()


def test_a_pick_names_a_module_and_the_walk_it_judges() -> None:
    def named(text: str) -> tuple[str, str, dict[str, str]]:
        p = modules.pick(text)
        return p.key, p.walk, p.options

    assert named("colours") == ("colours", "light", {})
    assert named("colours:dark") == ("colours:dark", "dark", {})
    assert named("colours:light") == ("colours", "light", {})            # its usual walk
    assert named("motion") == ("motion", "motion", {})
    assert named("localization:pt-BR") == ("localization:pt-BR", "language=pt-BR",
                                           {"language": "pt-BR"})
    assert modules.pick("colours:dark").label == "Colour and contrast (dark)"
    assert [p.key for p in modules.picks("keys, reader,keys")] == ["keys", "reader"]
    # nothing named: the modules that need no walk of their own, the replayed reader among them
    assert [p.key for p in modules.picks()] == ["reader", "keys", "colours", "words"]
    assert [p.key for p in modules.picks(" , ")] == ["reader", "keys", "colours", "words"]
    # "all" adds the ones with a walk of their own; the opt-in ones only run when named
    assert [p.key for p in modules.picks("all")] == [
        "reader", "keys", "colours", "colours:dark", "layout", "motion", "words"]
    assert [m.key for m in modules.ALL if m.opt_in] == ["by-ear", "localization"]
    assert [p.key for p in modules.picks("by-ear,localization:fr")] == [
        "by-ear", "localization:fr"]


def test_a_shot_only_module_is_refused_by_the_builder_not_run_blind() -> None:
    only_shots = Module("s", "S", "a", "w", judge_shot=lambda tools, shot: Result(PASSES, "ok"))
    assert builder.judge_shot(only_shots, Tools(None), Shot(PNG)).verdict == PASSES
    walks_only = Module("w", "W", "a", "w", judge=lambda tools, walked: Result(PASSES, "ok"))
    with pytest.raises(ConfigError, match="cannot judge a single screenshot"):
        builder.judge_shot(walks_only, Tools(None), Shot(PNG))


# ---- localization ---------------------------------------------------------------------------
def test_a_placeholder_is_certain_and_a_key_is_only_a_place_to_look() -> None:
    texts = ["Bonjour %1$s", "settings_title", "{count} articles", "home.header.title",
             "Rechercher", "100%", "Prix : 3,99 €", "@string/app_name", "en.wikipedia.org",
             "john_doe"]
    assert leftovers(texts) == [("placeholder", "Bonjour %1$s"),
                                ("placeholder", "{count} articles"),
                                ("placeholder", "@string/app_name")]
    assert leftovers(["100% sûr", "50 % de réduction", "user@example.org"]) == []
    # content that only looks like one: a percent-encoded address, a slip, a formula
    assert leftovers(["https://x.org/wiki/%d0%a0%d1%83", "100%sure", "the set {x} is open"]) == []
    assert leftovers(["Hello {name}", "%d items"]) == [("placeholder", "Hello {name}"),
                                                        ("placeholder", "%d items")]
    # a web address and a user name are shaped like a key: only someone looking can tell
    assert maybe_keys(texts) == ["settings_title", "home.header.title", "en.wikipedia.org",
                                 "john_doe"]
    seen: list[Request] = []
    obs = screen(el(0, "en.wikipedia.org"), el(1, "settings_title"))
    found = review_language(quiet(seen), PNG, "fr", obs)
    assert found.verdict == PASSES                           # the model reported neither
    assert found.raw == []
    assert "raw_key only if it is one" in seen[0].prompt
    assert "- en.wikipedia.org" in seen[0].prompt
    said = [{"kind": "raw_key", "words": "settings_title", "where": "the title",
             "what": "the name of the text is shown", "severity": "serious"}]
    assert review_language(quiet(findings=said), PNG, "fr", obs).verdict == FAILS


def test_texts_that_did_not_change_are_places_to_look() -> None:
    reference = frozenset({"Search", "Settings", "42", "OK", "Jupiter"})
    assert same_as(["Rechercher", "Settings", "42", "OK", "Jupiter"], reference) == [
        "Settings", "Jupiter"]                               # a number and "OK" are no hint
    assert right_to_left("ar")
    assert right_to_left("he-IL")
    assert not right_to_left("fr")


def test_the_language_review_tells_the_model_what_code_found() -> None:
    seen: list[Request] = []
    obs = screen(el(0, "Settings"), el(1, "Bonjour %s"), el(2, "Rechercher"))
    found = review_language(quiet(seen), PNG, "ar", obs, frozenset({"Settings"}))
    prompt = seen[0].prompt
    assert 'language "ar"' in prompt
    assert "right to left" in prompt
    assert "Shown raw, for certain" in prompt
    assert "- Bonjour %s" in prompt
    assert "Word for word the same" in prompt
    assert "- Settings" in prompt
    assert found.verdict == FAILS                            # the placeholder is certain
    assert found.raw == [("placeholder", "Bonjour %s")]
    clean = review_language(quiet(), PNG, "fr", screen(el(0, "Rechercher")))
    assert clean.verdict == PASSES


def test_the_localization_module_judges_a_walk_in_a_language_or_one_shot() -> None:
    module = modules.find("localization")
    assert module.judge is not None
    assert module.judge_shot is not None
    seen: list[Request] = []
    said = [{"kind": "untranslated", "words": "Settings", "where": "the toolbar",
             "what": "still in English", "severity": "serious"}]
    plain = Walked("a", "A", ended="completed",
                   steps=(step(screen(el(0, "Settings", resource_id="a:id/s"))),))
    walked = Walked("a", "A", ended="completed", walk="language=fr",
                    options={"language": "fr"}, reference=plain,
                    steps=(step(screen(el(0, "Settings", resource_id="a:id/s"))),))
    result = module.judge(Tools(quiet(seen, said)), walked)
    assert result.verdict == FAILS
    assert [(f.kind, f.severity, f.where) for f in result.findings] == [
        ("untranslated", SERIOUS, "Home")]
    assert "- Settings" in seen[0].prompt                    # the light walk's words were used
    assert result.facts == {"language": "fr", "screens": 1}
    no_language = module.judge(Tools(quiet()), Walked("a", "A", ended="completed"))
    assert no_language.verdict == UNKNOWN
    assert "which language" in no_language.summary
    stopped = module.judge(Tools(quiet()), Walked(
        "a", "A", ended="blocked", stopped_by="other", walk="language=fr",
        options={"language": "fr"}, outcome="nothing could be pressed", steps=walked.steps,
        reference=plain))
    assert "language_stuck" in [f.kind for f in stopped.findings]
    assert stopped.verdict == FAILS
    assert "could not be finished this way" in stopped.summary   # the summary says so too
    shot = module.judge_shot(Tools(quiet()), Shot(PNG, options={"language": "de"}))
    assert (shot.verdict, shot.facts["language"]) == (PASSES, "de")
    assert module.judge_shot(Tools(quiet()), Shot(PNG)).verdict == UNKNOWN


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


def test_a_walk_the_guard_stopped_is_not_held_against_the_app() -> None:
    def walked(stopped_by: str, ended: str = "blocked") -> Walked:
        return Walked("a", "A", ended=ended, stopped_by=stopped_by, walk="language=fr",
                      options={"language": "fr"}, outcome="could not open the result",
                      steps=(step(screen(el(0, "Rechercher", resource_id="a:id/s"))),),
                      reference=Walked("a", "A", ended="completed"))

    assert stuck(walked("guard"), "language_stuck") is None
    assert stuck(walked("other"), "language_stuck") is not None
    assert "safety guard stopped it" in cut_short(walked("guard"))
    assert "it stopped: other" in cut_short(walked("other"))
    assert cut_short(walked("", "completed")) == ""
    result = modules.find("localization").judge(Tools(quiet()), walked("guard"))  # type: ignore[misc]
    assert result.verdict == PASSES                          # the screens it saw are fine
    assert "ended early" in result.summary
    assert result.findings == ()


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
def test_screens_without_ids_are_not_all_the_same_kind() -> None:
    """Many apps give their controls no ids. Then where things sit tells screens apart."""
    login = [el(0, "Email", cls="android.view.View"), el(1, "Sign in", cls="android.view.View")]
    cart = [el(0, "Shoes", cls="android.view.View"), el(1, "Hat", cls="android.view.View"),
            el(2, "Pay", cls="android.view.View")]
    assert kind_of(login) != kind_of(cart)
    assert kind_of([el(0, "a", clickable=False)]) != kind_of(
        [el(i, str(i), clickable=False) for i in range(5)])           # by how much text
    french = [el(0, "E-mail", cls="android.view.View"), el(1, "Connexion", cls="android.view.View")]
    assert kind_of(login) == kind_of(french)                 # never by the words
    # with ids, the ids decide, as before: two articles of different length are one kind
    def article(rows: int) -> list[Element]:
        return [el(0, "Title", clickable=False, resource_id="a:id/title"),
                el(1, "Save", resource_id="a:id/save"),
                *(el(2 + i, f"line {i}", clickable=False) for i in range(rows))]
    assert kind_of(article(2)) == kind_of(article(9))


def test_a_stopped_walk_is_not_judged_by_any_module() -> None:
    """Stopped by a person or out of moves: "not checked", also for the light walk."""
    home = screen(el(0, "Search", focusable=True, resource_id="a:id/search",
                     bounds=(40, 200, 1040, 400)))
    stopped = Walked("a", "A", ended="partial", stopped_by="interrupted", outcome="stopped",
                     steps=(step(home, kind="tap", target=0, action="tap Search"),))
    for key in ("reader", "keys", "words", "colours"):
        module = modules.find(key)
        assert module.judge is not None
        result = module.judge(Tools(quiet()), stopped)
        assert result.verdict == UNKNOWN, key
        assert "did not get to an end" in result.summary


def test_a_walk_by_ear_that_something_else_stopped_is_not_a_failure() -> None:
    by_ear = modules.find("by-ear")
    assert by_ear.judge is not None
    plain = Walked("a", "A", ended="completed")

    def ended(stopped_by: str, reference: Walked | None = plain) -> Result:
        assert by_ear.judge is not None
        return by_ear.judge(Tools(None), Walked(
            "a", "A", ended="blocked", stopped_by=stopped_by, walk="by-ear",
            outcome="could not go on", reference=reference))

    # plain got through and by ear found no way on: a place to look, not a failure. A model
    # that could not finish with no picture does not show that a person could not
    stuck = ended("stuck")
    assert (stuck.verdict, [(f.kind, f.severity) for f in stuck.findings]) == (
        CHECK, [("blind_stuck", MINOR)])
    assert ended("not_offered").verdict == CHECK
    # "I ran out of moves" and other stops say nothing about doing it by ear
    assert ended("other").verdict == UNKNOWN
    assert ended("app_error").verdict == UNKNOWN
    assert ended("guard").verdict == UNKNOWN                 # journey's own guard stopped it
    assert ended("sign_in").verdict == UNKNOWN               # it needs an account either way
    assert ended("stuck", reference=None).verdict == UNKNOWN # nothing to compare with


def test_words_with_no_words_to_read_are_not_called_plain() -> None:
    words = modules.find("words")
    assert words.judge is not None
    assert words.judge_shot is not None
    blank = screen(el(0, "", clickable=False))
    walked = Walked("a", "A", ended="completed", steps=(step(blank),))
    asked = quiet()
    assert words.judge(Tools(asked), walked).verdict == UNKNOWN
    assert words.judge_shot(Tools(asked), Shot(PNG, blank)).verdict == UNKNOWN
    assert asked.requests == []                              # nothing was sent to a model


def test_all_can_stand_beside_the_modules_that_must_be_named() -> None:
    keys = [p.key for p in modules.picks("all,by-ear,localization:fr")]
    assert keys[-2:] == ["by-ear", "localization:fr"]
    assert keys[:2] == ["reader", "keys"]
    assert modules.picks("reader,all")[0].key == "reader"
    for bad in ("localization: fr", "localization:language=fr", "localization:fr;x"):
        with pytest.raises(ConfigError, match="is not a value"):
            modules.picks(bad)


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


def test_a_web_page_scrolled_further_is_still_the_same_screen() -> None:
    top, further = article("cite_ref-1", "Lead"), article("Discovery", "cite_ref-37", "History")
    assert kind_of(top) != kind_of(further)                  # its content changed
    assert frame_of(top) == frame_of(further)                # the app's own frame did not
    assert same_frame(top, further)
    assert own_ids(top) == {f"{APP}:id/back", f"{APP}:id/find", f"{APP}:id/page"}
    # with its contents drawer open it is another screen
    opened = article("cite_ref-1", "Lead", drawer=True)
    assert frame_of(opened) != frame_of(top)
    assert not same_frame(opened, top)
    # a screen with no ids of the app's own goes by its kind, as before
    bare = [el(0, "One", cls="android.view.View"), el(1, "Two", cls="android.view.View")]
    assert frame_of(bare) == kind_of(bare)


def test_larger_text_pushing_a_control_off_the_screen_is_still_the_same_screen() -> None:
    names = ["back", "find", "page", "save", "share", "lang", "theme", "more"]
    full = [el(i, n, resource_id=f"{APP}:id/{n}") for i, n in enumerate(names)]
    fewer = full[:-1]                                        # one of eight is off the screen
    assert frame_of(full) != frame_of(fewer)
    assert same_frame(full, fewer)
    assert not same_frame(full, full[:4])                    # half of them gone: another screen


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


def test_boxes_that_stayed_as_tall_do_not_say_the_text_did_not_grow() -> None:
    """An article under fixed bars: the only texts found again with the largest text are
    the bars' own, in boxes of a fixed height. That was once filed as "no text on this
    screen is bigger", which the picture plainly denied. Box heights cannot say it, so
    code no longer does; text that stayed small is the model's to see, and is one to
    look at."""
    def bars(shot: int) -> Observation:
        return screen(*(el(i, name, resource_id=f"com.example:id/t{i}",
                           bounds=(216 * i, 2148, 216 * i + 216, 2337))
                        for i, name in enumerate(("Save", "Language", "Find in article"))))

    large = Walked("a", "A", walk="large-text", ended="completed",
                   steps=(step(bars(2), "Article"),))
    nothing = FakeLLM(lambda r: {"findings": [], "summary": "fine"})
    assert LAYOUT.judge is not None
    assert LAYOUT.judge(Tools(nothing), large).findings == ()
    assert "same_size" not in modules.rules()["layout"]
    small = FakeLLM(lambda r: {"summary": "one", "findings": [
        {"kind": "did_not_grow", "where": "bottom bar", "what": "labels stayed small",
         "severity": "serious"}]})
    found = LAYOUT.judge(Tools(small), large)
    assert [(f.kind, f.severity) for f in found.findings] == [("did_not_grow", MINOR)]
    assert found.verdict == CHECK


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


def test_words_read_only_what_the_screen_shows() -> None:
    """A content description is read out, not shown ("Open navigation drawer" on a menu
    icon): it is not the app's wording on screen. A screen that gives its words only as
    descriptions (Flutter) is the exception."""
    native = screen(el(0, "Saved articles", clickable=False),
                    el(1, "Reading lists", clickable=False),
                    el(2, "", desc="Open navigation drawer"))
    seen: list[Request] = []
    words = modules.find("words")
    assert words.judge is not None
    words.judge(Tools(quiet(seen)), Walked("a", "A", ended="completed", steps=(step(native),)))
    assert "Saved articles" in seen[0].prompt
    assert "Open navigation drawer" not in seen[0].prompt
    flutter = screen(el(0, "", desc="Search a product"), el(1, "", desc="Scan"))
    assert texts_of(flutter.elements, spoken=False) == ["Search a product", "Scan"]


def test_walking_by_ear_is_said_to_use_a_model() -> None:
    """Judging the walk is code, but every move of the walk was the model's."""
    assert modules.find("by-ear").uses_model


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

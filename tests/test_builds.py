import hashlib
import logging
import multiprocessing
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import mobile_app_depot as mab
import pytest
from journey_core.catalog import RULE_SCOPES
from journey_core.errors import ConfigError
from journey_core.workspace import Workspace

from journey import builds, cli, pipeline
from journey.catalog import Platform, find_app, read_catalog
from journey.config import Settings
from test_fresh_start import WALKING, phone, set_up
from walk_helpers import FakeLLM, add_op, tap, turn

PACKAGE = "org.wikipedia"


def _build(app_id: str, name: str = "Binary Eye") -> mab.Build:
    return mab.Build(mab.Platform.ANDROID, app_id, name, "1.0", "7", (Path("a.apk"),),
                     ("0" * 64,), source="f-droid")


def test_a_new_app_is_added_to_apps_toml(tmp_path: Path,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    monkeypatch.setattr(mab, "get", lambda *a: _build("de.example.eye"))
    added = builds.add(ws, "de.example.eye", store="f-droid")
    again = builds.add(ws, "de.example.eye", store="f-droid")
    assert added.new
    assert not again.new
    assert added.app.id == again.app.id == "binary-eye"
    assert [a.package(Platform.ANDROID) for a in read_catalog(ws.catalog)] == [
        "de.example.eye"]


def test_a_known_app_is_kept_as_it_is(tmp_path: Path,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    monkeypatch.setattr(mab, "add", lambda *a: _build("org.wikipedia", "Wikipedia"))
    added = builds.add(ws, "x.apk")
    assert not added.new
    assert added.app.id == "wikipedia"
    assert not ws.catalog.exists()


def test_a_name_that_is_taken_gets_a_number(tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mab, "add", lambda *a: _build("org.other.wiki", "Wikipedia"))
    assert builds.add(Workspace(tmp_path), "x.apk").app.id == "wikipedia-2"


def test_a_build_the_package_refuses_is_a_config_error(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*a: object) -> mab.Build:
        raise mab.StoreRefused("limit reached")
    monkeypatch.setattr(mab, "get", refuse)
    with pytest.raises(ConfigError, match="limit"):
        builds.add(Workspace(tmp_path), "de.example.eye", store="google-play")


def test_a_new_ios_app_is_added_by_its_bundle(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    build = mab.Build(mab.Platform.IOS, "com.example.Notes", "Notes", "2.0", "9",
                      (Path("n.ipa"),), ("0" * 64,), source="app-store")
    seen: list[object] = []
    monkeypatch.setattr(mab, "get", lambda *a: seen.append(a) or build)
    added = builds.add(ws, "com.example.Notes", store="app-store", platform=Platform.IOS)
    assert added.new
    assert added.app.package(Platform.IOS) == "com.example.Notes"
    assert seen[0][0] is mab.Platform.IOS


def test_the_store_tells_the_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []
    monkeypatch.setattr(mab, "get", lambda *a: seen.append(a[0]) or _build("de.example.eye"))
    builds.add(Workspace(tmp_path), "com.example.Notes", store="app-store")
    builds.add(Workspace(tmp_path), "de.example.eye", store="f-droid")
    assert seen == [mab.Platform.IOS, mab.Platform.ANDROID]
    with pytest.raises(ConfigError, match="no store named 'steam'"):
        builds.add(Workspace(tmp_path), "de.example.eye", store="steam")


# ---- one app on both platforms ---------------------------------------------------------
def _ios(app_id: str, name: str, **extra: str) -> mab.Build:
    return mab.Build(mab.Platform.IOS, app_id, name, "2.0", "9", (Path("n.ipa"),),
                     ("0" * 64,), source="app-store", extra=extra)


def _add(ws: Workspace, monkeypatch: pytest.MonkeyPatch, build: mab.Build) -> builds.Added:
    monkeypatch.setattr(mab, "add", lambda *a: build)
    return builds.add(ws, "x")


def test_the_other_platforms_version_joins_the_app(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    assert _add(ws, monkeypatch, _build("com.example.notes", "Notes")).new
    added = _add(ws, monkeypatch, _ios("com.example.Notes", "notes"))
    assert (added.new, added.joined, added.app.id) == (False, True, "notes")
    [app] = read_catalog(ws.catalog)
    assert (app.package(Platform.ANDROID), app.package(Platform.IOS)) == (
        "com.example.notes", "com.example.Notes")
    assert not _add(ws, monkeypatch, _ios("com.example.Notes", "Notes")).joined    # known now
    other = _add(ws, monkeypatch, _ios("org.other.notes", "Notes"))
    assert (other.new, other.app.id) == (True, "notes-2")     # that app has an iOS version


MINE = f"""# my apps, in my own words
[[app]]
id = "shop"
name = "Shop"
android_package = "com.acme.shop"   # the main one
sites = ["acme.example"]

[[app.scope_rule]]
pattern = "Debug"
scope = "{next(iter(RULE_SCOPES))}"
why = "not for people"

[[app]]
id = "eye"
name = "Binary Eye"
android_package = "de.example.eye"
"""


def test_joining_changes_one_line_of_a_file_written_by_hand(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    ws.catalog.write_text(MINE)
    assert _add(ws, monkeypatch, _ios("com.acme.Shop", "Shop")).joined
    line = 'android_package = "com.acme.shop"   # the main one\n'
    assert ws.catalog.read_text() == MINE.replace(line, line + 'ios_bundle = "com.acme.Shop"\n')


def test_an_entry_that_cannot_be_changed_safely_is_left_alone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    mine = ('[[app]]\nid = "shop"\nname = "Shop"\nandroid_package = "com.acme.shop"\n'
            'ios_bundle = ""\n')
    ws.catalog.write_text(mine)
    assert _add(ws, monkeypatch, _ios("com.acme.Shop", "Shop")).new
    assert ws.catalog.read_text().startswith(mine)
    assert [a.id for a in read_catalog(ws.catalog)] == ["shop", "shop-2"]


# ---- apps.toml is never lost -----------------------------------------------------------
def _add_many(home: Path, worker: int, start: Any, said: Any) -> None:
    """Five apps from one process (nothing is read or downloaded: the build is made up)."""
    start.wait()
    for n in range(5):
        build = _build(f"com.example.w{worker}n{n}", f"App {worker} {n}")
        mab.add = lambda *a, build=build: build
        try:
            builds.add(Workspace(home), "x.apk")
        except Exception as err:
            said.put(f"{type(err).__name__}: {err}")
    said.put("")


def test_processes_that_add_at_once_lose_nothing(tmp_path: Path) -> None:
    spawn = multiprocessing.get_context("spawn")
    start, said = spawn.Barrier(4), spawn.Queue()
    workers = [spawn.Process(target=_add_many, args=(tmp_path, n, start, said))
               for n in range(4)]
    for worker in workers:
        worker.start()
    errors = []
    for _ in workers:
        while error := said.get(timeout=60):
            errors.append(error)
    for worker in workers:
        worker.join()
    assert errors == []
    assert {a.package(Platform.ANDROID) for a in read_catalog(Workspace(tmp_path).catalog)} == {
        f"com.example.w{w}n{n}" for w in range(4) for n in range(5)}


def test_a_full_disk_leaves_apps_toml_as_it_was(tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    _add(ws, monkeypatch, _build("com.example.one", "One"))
    before = ws.catalog.read_text()

    def full(fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("journey_core.files.os.fsync", full)
    with pytest.raises(ConfigError, match="No space left"):
        _add(ws, monkeypatch, _build("com.example.two", "Two"))
    assert ws.catalog.read_text() == before
    tomllib.loads(before)


# ---- which build is walked -------------------------------------------------------------
class Device:
    """The phone's side of the depot: the release it has, and what was installed on it."""

    def __init__(self, there: mab.Release | None, refuses: str = "") -> None:
        self.there, self.refuses = there, refuses
        self.put: list[mab.Build] = []

    def installed(self, platform: mab.Platform, package: str, device: str) -> mab.Release | None:
        return self.there

    def install(self, build: mab.Build, device: str) -> None:
        if self.refuses:
            raise mab.InstallFailed(self.refuses)
        self.put.append(build)
        self.there = build.release


def _keep(ws: Workspace, version: str, number: str, content: str = "") -> mab.Build:
    content = content or f"{version} {number}"
    file = ws.home / "made" / content / "app.apk"
    file.parent.mkdir(parents=True)
    file.write_text(content)
    return builds.shelf(ws).put(mab.Build(
        mab.Platform.ANDROID, PACKAGE, "App", version, number, (file,),
        (hashlib.sha256(content.encode()).hexdigest(),)))


Walked = Callable[..., tuple[Device, str]]


@pytest.fixture
def walked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
           caplog: pytest.LogCaptureFixture) -> Walked:
    """Get the phone ready for a walk, and return the phone and what was said."""
    def run(there: mab.Release | None, refuses: str = "",
            from_snapshot: str = "") -> tuple[Device, str]:
        device = Device(there, refuses)
        monkeypatch.setattr(mab, "installed", device.installed)
        monkeypatch.setattr(mab, "install", device.install)
        with caplog.at_level(logging.INFO):
            builds.install_kept(Workspace(tmp_path), Platform.ANDROID, PACKAGE, "emulator-5554",
                                present=there is not None, from_snapshot=from_snapshot)
        return device, caplog.text
    return run


def test_nothing_is_asked_or_installed_when_no_build_is_kept(walked: Walked) -> None:
    device, said = walked(mab.Release("1.0", "1"))
    assert (device.put, said) == ([], "")


def test_the_kept_build_is_put_on_a_phone_without_the_app(walked: Walked,
                                                          tmp_path: Path) -> None:
    kept = _keep(Workspace(tmp_path), "1.0", "1")
    device, said = walked(None)
    assert device.put == [kept]
    assert "installed org.wikipedia 1.0 (1)" in said


def test_a_newer_kept_build_replaces_the_one_on_the_phone(walked: Walked,
                                                          tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "1.9", "1")
    kept = _keep(Workspace(tmp_path), "1.10", "2")
    device, said = walked(mab.Release("1.9", "1"))
    assert device.put == [kept]
    assert "replaced org.wikipedia 1.9 (1)" in said
    assert "newer kept build 1.10 (2)" in said


def test_an_app_is_never_put_back_to_an_older_build(walked: Walked, tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "1.0", "1")
    device, said = walked(mab.Release("2.0", "5"))
    assert device.put == []
    assert "walking org.wikipedia 2.0 (5)" in said
    assert "the newest kept build is 1.0 (1)" in said


def test_the_same_build_is_walked_as_it_is(walked: Walked, tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "1.0", "1")
    device, said = walked(mab.Release("1.0", "1"))
    assert device.put == []
    assert "walking org.wikipedia 1.0 (1)" in said


def test_an_app_built_again_without_a_new_number_is_installed(walked: Walked,
                                                              tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "1.0", "1", "monday")
    tuesday = _keep(Workspace(tmp_path), "1.0", "1", "tuesday")
    device, said = walked(mab.Release("1.0", "1"))
    assert device.put == [tuesday]
    assert "the one added last" in said


def test_a_snapshot_that_comes_back_for_every_journey_keeps_its_own_build(
        walked: Walked, tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "2.0", "2")
    device, said = walked(mab.Release("1.0", "1"), from_snapshot="clean")
    assert device.put == []
    assert "walking org.wikipedia 1.0 (1), which is in the snapshot 'clean'" in said


def test_a_phone_that_refuses_the_kept_build_stops_the_walk(walked: Walked,
                                                            tmp_path: Path) -> None:
    _keep(Workspace(tmp_path), "2.0", "2")
    with pytest.raises(ConfigError, match=r"1\.0 \(1\) is there now.*Nothing was removed"):
        walked(mab.Release("1.0", "1"), refuses="signed with another key")


def test_a_version_that_cannot_be_read_is_said(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               caplog: pytest.LogCaptureFixture) -> None:
    _keep(Workspace(tmp_path), "2.0", "2")

    def silent(*_: object) -> None:
        raise mab.BuildError("adb: no answer")

    monkeypatch.setattr(mab, "installed", silent)
    builds.install_kept(Workspace(tmp_path), Platform.ANDROID, PACKAGE, "emulator-5554",
                        present=True)
    assert "could not be compared" in caplog.text


# ---- an app nobody has written about ---------------------------------------------------
def test_an_empty_list_is_walked_by_looking_around(tmp_path: Path) -> None:
    """Research found nothing: the explorer looks around, adds a journey and walks it."""
    ctx = pipeline.Context(Settings(home=tmp_path, quiet_seconds=60, max_free_moves=3,
                                    settle_seconds=0),
                           Workspace(tmp_path), find_app("wikipedia"), Platform.ANDROID)
    device = phone()
    set_up(device)
    device.save_snapshot("clean")
    walked: list[str] = []

    def answer(request: Any) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        if "review" in request.system:
            return {"findings": [], "summary": "fine"}
        if WALKING in request.prompt:
            walked.append(request.prompt.split(WALKING)[1].split("]")[0].lstrip("["))
            return turn(state="completed", screen=device.current)
        if device.current in ("welcome", "region"):
            return turn(tap(1), screen=device.current)                # its one button
        if "looking around" in ctx.space.events.read_text():
            return turn(tap(1), ops=[add_op("Find an article")], screen=device.current)
        return turn(state="completed", screen=device.current)         # getting ready

    result = pipeline.explore(ctx, llm=FakeLLM(answer), device=device, snapshot="clean")
    book = pipeline.read_book(ctx.space)
    assert book is not None
    [journey] = book["journeys"]
    assert (journey["name"], journey["status"]) == ("Find an article", "completed")
    assert set(walked) == {"find-an-article"}
    assert "looked around for 3 moves" in result.stopped


# ---- what the command says ---------------------------------------------------------------
def test_the_command_does_not_promise_to_walk_an_app_store_build(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    store = _ios("com.example.Notes", "Notes", fairplay="yes", platforms="iPhoneOS")
    monkeypatch.setattr(mab, "get", lambda *a: store)
    assert cli.main(["add", "com.example.Notes", "--from", "app-store"]) == 0
    out = capsys.readouterr().out
    assert "kept com.example.Notes 2.0 (9)" in out
    assert "walks on an iPhone are switched off for now" in out
    assert "journey run" not in out
    mine = _ios("com.example.Todo", "Todo", fairplay="no", platforms="iPhoneSimulator",
                note="a word to the person")
    monkeypatch.setattr(mab, "add", lambda *a: mine)
    assert cli.main(["add", "Todo.app"]) == 0
    out = capsys.readouterr().out
    assert "note: a word to the person" in out
    assert "journey run todo --platform ios" in out

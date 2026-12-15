import hashlib
from pathlib import Path

import mobile_app_depot as mab
import pytest
from journey_core.errors import ConfigError
from journey_core.workspace import Workspace

from journey import builds
from journey.catalog import Platform, read_catalog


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


def test_install_kept_only_when_a_build_is_kept(tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    put: list[str] = []
    monkeypatch.setattr(mab, "install", lambda build, device: put.append(device))
    assert not builds.install_kept(ws, Platform.ANDROID, "de.example.eye", "emulator-5554")
    file = tmp_path / "eye.apk"
    file.write_bytes(b"x")
    kept = mab.Build(mab.Platform.ANDROID, "de.example.eye", "Eye", "1", "7", (file,),
                     (hashlib.sha256(b"x").hexdigest(),))
    builds.shelf(ws).put(kept)
    assert builds.install_kept(ws, Platform.ANDROID, "de.example.eye", "emulator-5554")
    assert put == ["emulator-5554"]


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

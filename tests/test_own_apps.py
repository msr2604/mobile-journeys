"""Your own apps (apps.toml) and their source from any git repository or folder."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from journey.catalog import Framework, Platform, all_apps, find_app
from journey.cli import main
from journey.errors import ConfigError
from journey.source import checkout
from journey.source.checkout import clone_url, ensure_checkout, local_folder, mask
from journey.workspace import Workspace

MINE = """
[[app]]
id = "acme-shop"
name = "Acme Shop"
android_package = "com.acme.shop"
android_repo = "git@git.acme.internal:mobile/shop-android.git"
ios_repo = "https://ci-bot:s3cret@git.acme.internal/mobile/shop-ios.git"

[[app]]
id = "wikipedia"
name = "Wikipedia (our fork)"
android_package = "org.wikipedia"
android_repo = "~/code/wikipedia-fork"
"""


def catalog(tmp_path: Path, text: str = MINE) -> Path:
    path = tmp_path / "apps.toml"
    path.write_text(text)
    return path


def test_your_apps_join_the_built_in_ones_and_win_on_the_same_id(tmp_path: Path) -> None:
    own = catalog(tmp_path)
    apps = {a.id: a for a in all_apps(own)}
    assert apps["acme-shop"].own
    assert apps["acme-shop"].kind == "app"                  # optional fields have defaults
    assert apps["wikipedia"].name == "Wikipedia (our fork)"
    assert "pocket-casts" in apps                           # the rest of the built-in list
    assert find_app("com.acme.shop", own).id == "acme-shop"
    assert find_app("Acme Shop", own).id == "acme-shop"
    assert all_apps() == all_apps(tmp_path / "missing.toml")  # no file: built-in only


@pytest.mark.parametrize(("written", "framework"), [
    ("native", Framework.NATIVE), ("React Native", Framework.REACT_NATIVE),
    ("react_native", Framework.REACT_NATIVE), (" Flutter ", Framework.FLUTTER),
    ("native-compose", Framework.NATIVE_COMPOSE), ("SwiftUI", Framework.SWIFTUI)])
def test_a_framework_is_read_whatever_its_case_or_spacing(
        tmp_path: Path, written: str, framework: Framework) -> None:
    text = f'[[app]]\nid = "acme"\nname = "Acme"\nandroid_package = "a.b"\nframework = "{written}"'
    (app,) = [a for a in all_apps(catalog(tmp_path, text)) if a.id == "acme"]
    assert app.framework is framework


def test_an_unknown_framework_names_the_ones_allowed(tmp_path: Path) -> None:
    text = '[[app]]\nid = "acme"\nname = "Acme"\nandroid_package = "a.b"\nframework = "xamarin"'
    with pytest.raises(ConfigError, match=r"allowed: native, native-views, .*react-native"):
        all_apps(catalog(tmp_path, text))


def test_every_built_in_app_has_a_known_framework() -> None:
    assert all(isinstance(a.framework, Framework) for a in all_apps())


@pytest.mark.parametrize(("text", "says"), [
    ('[[app]]\nid = "Acme Shop"\nname = "x"\nandroid_package = "a"', "lower-case"),
    ('[[app]]\nid = "acme"\nandroid_package = "a"', "needs a name"),
    ('[[app]]\nid = "acme"\nname = "Acme"', "android_package or ios_bundle"),
    ('[[app]]\nid = "acme"\nname = "Acme"\nandroid_package = "a"\ncolour = "red"', "unknown"),
    ("[[app]\nid = ", "not valid TOML"),
])
def test_a_mistake_in_apps_toml_is_named_plainly(tmp_path: Path, text: str, says: str) -> None:
    with pytest.raises(ConfigError, match=says):
        all_apps(catalog(tmp_path, text))


def test_research_never_reads_the_hosts_that_serve_the_source(tmp_path: Path) -> None:
    acme = find_app("acme-shop", catalog(tmp_path))
    assert acme.source_hosts() == ("git.acme.internal",)
    assert find_app("wikipedia").source_hosts() == ()      # owner/name: github, always blocked


@pytest.mark.parametrize(("repo", "url"), [
    ("wikimedia/apps-android-wikipedia", "https://github.com/wikimedia/apps-android-wikipedia.git"),
    ("https://gitlab.com/team/app.git", "https://gitlab.com/team/app.git"),
    ("git@git.acme.internal:mobile/shop.git", "git@git.acme.internal:mobile/shop.git"),
    ("ssh://git@git.acme.internal:2222/mobile/shop.git",
     "ssh://git@git.acme.internal:2222/mobile/shop.git"),
])
def test_any_git_address_is_cloned_as_given(repo: str, url: str) -> None:
    assert clone_url(repo) == url
    assert local_folder(repo) is None


def test_a_folder_is_read_where_it_is(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    folder = str(tmp_path / "app")
    assert local_folder(folder) == tmp_path / "app"
    assert local_folder("~/code/app") == Path.home() / "code" / "app"
    assert ensure_checkout(folder, tmp_path / "unused") == tmp_path / "app"
    with pytest.raises(ConfigError, match="does not exist"):
        ensure_checkout(str(tmp_path / "nowhere"), tmp_path / "unused")


def test_a_token_in_a_url_never_shows_in_a_message_or_a_folder_name(tmp_path: Path) -> None:
    url = "https://ci-bot:s3cret@git.acme.internal/mobile/shop-ios.git"
    assert "s3cret" not in mask(f"fatal: could not read from {url}")
    folder = Workspace(tmp_path).checkout(url)
    assert "s3cret" not in str(folder)
    assert folder.name == "git.acme.internal_mobile_shop-ios"
    assert Workspace(tmp_path).checkout("wikimedia/apps-android-wikipedia").name == \
        "wikimedia_apps-android-wikipedia"                  # existing checkouts keep their place


def test_git_never_stops_to_ask_for_a_password(monkeypatch: Any) -> None:
    seen: dict[str, Any] = {}

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 128, "", "fatal: https://bot:tok@h/x: denied")

    monkeypatch.setattr(checkout.subprocess, "run", run)
    with pytest.raises(ConfigError) as err:
        ensure_checkout("https://bot:tok@h/x.git", Path("/nonexistent/dest"))
    assert seen["GIT_TERMINAL_PROMPT"] == "0"
    assert "BatchMode=yes" in seen["GIT_SSH_COMMAND"]
    assert "tok" not in str(err.value)
    assert "your own git sign-in" in str(err.value)


def test_the_commands_use_your_apps(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    catalog(tmp_path)
    assert main(["apps"]) == 0
    assert "acme-shop" in capsys.readouterr().out
    assert main(["status", "acme-shop"]) == 0


def test_an_app_without_a_repository_says_how_to_add_one(tmp_path: Path,
                                                          monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    catalog(tmp_path, '[[app]]\nid = "acme"\nname = "Acme"\nandroid_package = "com.acme"')
    assert main(["analyze", "acme"]) == 2                   # a clear error, not a crash
    assert find_app("acme", tmp_path / "apps.toml").repo(Platform.ANDROID) == ""


def test_an_app_can_name_the_snapshot_its_walks_start_from(tmp_path: Path) -> None:
    own = catalog(tmp_path, '[[app]]\nid = "acme"\nname = "Acme"\nandroid_package = "a.b"\n'
                            'snapshot = "acme-clean"\n')
    assert find_app("acme", own).snapshot == "acme-clean"
    assert find_app("wikipedia").snapshot == ""              # built-in apps name none

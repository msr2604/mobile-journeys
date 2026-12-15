"""App builds from a file or a store, through mobile-app-builds: the one bridge to it.

- `add`: keep a build (an APK, an IPA, a folder of splits, or the newest free build from a
  store) and make sure journey knows the app: an app already known by its package is kept
  as it is; a new one is added to your apps.toml.
- `install_kept`: put the newest kept build on a phone that lacks the app, before a walk.

Builds are kept in `<workspace>/builds/<platform>/<package>/<build number>/`.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import mobile_app_builds as mab
from journey_core.catalog import App, Platform
from journey_core.errors import ConfigError
from journey_core.workspace import Workspace

from journey.catalog import all_apps, read_catalog


@dataclass(frozen=True)
class Added:
    app: App
    build: mab.Build
    new: bool                       # the app was added to apps.toml just now


def shelf(workspace: Workspace) -> mab.Shelf:
    return mab.Shelf(workspace.home / "builds")


def add(workspace: Workspace, what: str, *, store: str = "",
        platform: Platform = Platform.ANDROID) -> Added:
    """Keep the build `what` names (a file, or with `store` an app id) and return the app."""
    try:
        if store:
            build = mab.get(mab.Platform(platform.value), what, store, shelf(workspace))
        else:
            build = mab.add(Path(what).expanduser(), shelf(workspace))
    except (mab.BuildError, ValueError) as err:
        raise ConfigError(str(err)) from None
    known = _known(workspace, build)
    if known is not None:
        return Added(known, build, new=False)
    return Added(_register(workspace, build), build, new=True)


def install_kept(workspace: Workspace, platform: Platform, package: str, device: str) -> bool:
    """Install the newest kept build of `package` on `device`. False when none is kept."""
    try:
        build = shelf(workspace).latest(mab.Platform(platform.value), package)
        if build is None:
            return False
        mab.install(build, device)
    except (mab.BuildError, ValueError) as err:
        raise ConfigError(f"{package} is not installed on {device}, and the kept build "
                          f"could not be installed: {err}") from None
    return True


def _known(workspace: Workspace, build: mab.Build) -> App | None:
    platform = Platform(build.platform.value)
    return next((a for a in all_apps(workspace.catalog)
                 if a.package(platform) == build.app_id), None)


def _register(workspace: Workspace, build: mab.Build) -> App:
    """Add the app to apps.toml, checked by reading the file back (left as it was on a
    failure)."""
    taken = {a.id for a in all_apps(workspace.catalog)}
    app_id = _free_id(build, taken)
    field = "android_package" if build.platform is mab.Platform.ANDROID else "ios_bundle"
    entry = (f"\n[[app]]\nid = {_q(app_id)}\nname = {_q(build.name or build.app_id)}\n"
             f"{field} = {_q(build.app_id)}\nframework = {_q(build.framework)}\n"
             f"# added by `journey add` from {build.source or 'a file'}, version "
             f"{_comment(build.version)}\n")
    path = workspace.catalog
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(before + entry, encoding="utf-8")
    try:
        return next(a for a in read_catalog(path) if a.id == app_id)
    except (ConfigError, StopIteration) as err:
        path.write_text(before, encoding="utf-8")
        raise ConfigError(f"could not add {build.app_id} to {path}: {err}") from None


def _free_id(build: mab.Build, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (build.name or "").lower()).strip("-")
    if not base:
        base = re.sub(r"[^a-z0-9]+", "-", build.app_id.lower().rsplit(".", 1)[-1]).strip("-")
    base = base or "app"
    found, n = base, 2
    while found in taken:
        found, n = f"{base}-{n}", n + 1
    return found


def _q(text: str) -> str:
    """A TOML basic string (JSON's escapes are TOML's)."""
    return json.dumps(text, ensure_ascii=False)


def _comment(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text)

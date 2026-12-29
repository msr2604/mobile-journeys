"""App builds from a file or a store, through mobile-app-depot: the one bridge to it.

- `add`: keep a build (an APK, an IPA, a folder of splits, or the newest free build from a
  store) and make sure journey knows the app: an app already known by its package is kept
  as it is; the other platform's version of an app in your apps.toml joins that app; a new
  one is added to your apps.toml.
- `find`: the app a person named, by its name or by handing over a build.
- `install_kept`: before a walk, put the newest kept build on a phone that lacks the app or
  has an older one, and say which build is walked.

Builds are kept in `<workspace>/builds/<platform>/<package>/<version, number, hash>/`.
"""

import fcntl
import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import mobile_app_depot as mab
from journey_core.catalog import App, Platform, parse_catalog
from journey_core.errors import ConfigError
from journey_core.files import write_atomic
from journey_core.workspace import Workspace

from journey.catalog import all_apps, find_app

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Added:
    app: App
    build: mab.Build
    new: bool                       # the app was added to apps.toml just now
    joined: bool = False            # ...or this platform was added to an app there


def shelf(workspace: Workspace) -> mab.Shelf:
    return mab.Shelf(workspace.home / "builds")


def add(workspace: Workspace, what: str, *, store: str = "",
        platform: Platform | None = None) -> Added:
    """Keep the build `what` names (a file, or with `store` an app id) and return the app.
    The store tells the platform, unless `platform` says it; a file tells its own."""
    try:
        if store:
            where = mab.Platform(platform.value) if platform else mab.platform_of(store)
            build = mab.get(where, what, store, shelf(workspace))
        else:
            build = mab.add(Path(what).expanduser(), shelf(workspace))
    except (mab.BuildError, ValueError) as err:
        raise ConfigError(str(err)) from None
    return _known(workspace, build) or _register(workspace, build)


def find(workspace: Workspace, what: str, *, store: str = "",
         platform: Platform | None = None) -> tuple[App, Platform, mab.Build | None]:
    """The app `what` names, on which platform, and its build when one was handed over now.
    `what`: an app journey knows, or a build as `add` takes it. A known name comes first,
    so a folder that happens to have it is not taken for a build."""
    app = None
    if not store:
        try:
            app = find_app(what, workspace.catalog)
        except ConfigError:
            if not Path(what).expanduser().exists():
                raise
    if app is None:
        added = add(workspace, what, store=store, platform=platform)
        its = Platform(added.build.platform.value)
        if platform not in (None, its):
            raise ConfigError(f"{what} is an {its.label} build, not {platform.label}")
        return added.app, its, added.build
    has = [p for p in Platform if app.package(p)]
    if platform is None and len(has) > 1:
        # the package or the bundle says it, where it is one platform's alone
        has = [p for p in has if app.package(p) == what and
               sum(app.package(q) == what for q in has) == 1] or has
    if platform is None and len(has) != 1:
        raise ConfigError(f"{app.name} is on Android and iPhone: say which, with "
                          "--platform android or --platform ios")
    return app, platform or has[0], None


def iphone_only(build: mab.Build) -> bool:
    """An iOS build no simulator can run: from the App Store, or made for a real iPhone."""
    made_for = build.extra.get("platforms", "")
    return build.platform is mab.Platform.IOS and (
        build.extra.get("fairplay") == "yes"
        or bool(made_for and "iPhoneSimulator" not in made_for))


def install_kept(workspace: Workspace, platform: Platform, package: str, device: str, *,
                 present: bool, from_snapshot: str = "") -> None:
    """See that `device` has the newest kept build of `package`, and say which build is
    walked. Does nothing when no build is kept. `present`: the app is on the device now.

    An older copy is replaced, and its data stays. An app is never removed, and never put
    back to an older build: that is the person's to do. `from_snapshot`: the snapshot that
    is loaded again before every journey. It brings its own copy of the app back, so
    nothing is replaced, and the walk says so."""
    depot = mab.Platform(platform.value)
    try:
        kept = shelf(workspace).latest(depot, package)
    except (mab.BuildError, ValueError) as err:
        raise ConfigError(str(err)) from None
    if kept is None:
        return
    there = _on_device(depot, package, device) if present else None
    if present and there is None:
        return                           # it was said that the build cannot be told
    if there is None:
        _install(kept, device, "")
        log.info("installed %s %s on %s from the kept build", package, kept.release, device)
    elif from_snapshot and there != kept.release:
        log.warning("walking %s %s, which is in the snapshot %r; the newest kept build is %s. "
                    "To walk that one, install it and save the snapshot again",
                    package, there, from_snapshot, kept.release)
    elif kept.release.order > there.order:
        _install(kept, device, f"{there} is there now")
        log.warning("replaced %s %s on %s with the newer kept build %s (the app's data "
                    "stays)", package, there, device, kept.release)
    elif kept.release != there:
        log.warning("walking %s %s, which is on %s; the newest kept build is %s, not newer, so "
                    "it was not installed. To walk that one, remove the app from the phone "
                    "first", package, there, device, kept.release)
    elif not from_snapshot and _built_again(workspace, kept):
        # the same version and number, with other files: the phone cannot tell them apart
        _install(kept, device, f"{there} is there now")
        log.info("installed %s %s on %s again: several builds with that version are kept, and "
                 "this is the one added last", package, kept.release, device)
    else:
        log.info("walking %s %s, the version of the newest kept build", package, there)


def _on_device(platform: mab.Platform, package: str, device: str) -> mab.Release | None:
    """The release on the device. One that cannot be read is said, and is no reason to stop:
    the app is there, and is walked as it is."""
    try:
        there = mab.installed(platform, package, device)
    except (mab.BuildError, ValueError) as err:
        log.warning("walking the %s that is on %s: its version could not be compared with the "
                    "kept build (%s)", package, device, err)
        return None
    return there or mab.Release("", "")


def _install(build: mab.Build, device: str, now: str) -> None:
    try:
        mab.install(build, device)
    except (mab.BuildError, ValueError) as err:
        raise ConfigError(
            f"the kept build {build.release} of {build.app_id} could not be installed on "
            f"{device}{f' ({now})' if now else ''}: {err}. Nothing was removed. To go on, "
            f"remove the app from the phone yourself, or the kept build: "
            f"{build.files[0].parent}") from None


def _built_again(workspace: Workspace, build: mab.Build) -> bool:
    """More than one build with this version and number is kept."""
    kept = shelf(workspace).all(build.platform, build.app_id)
    return sum(b.release == build.release for b in kept) > 1


def _known(workspace: Workspace, build: mab.Build) -> Added | None:
    platform = Platform(build.platform.value)
    app = next((a for a in all_apps(workspace.catalog) if a.package(platform) == build.app_id),
               None)
    return Added(app, build, new=False) if app else None


def _register(workspace: Workspace, build: mab.Build) -> Added:
    """Put the app in apps.toml. The new text is checked before it is written, and written
    whole, so a failure leaves the file as it was. One process at a time: each reads what
    the one before it wrote."""
    path = workspace.catalog.resolve()           # a link stays a link
    try:
        with _locked(path):
            known = _known(workspace, build)     # added while this one waited
            if known is not None:
                return known
            before = path.read_text(encoding="utf-8") if path.exists() else ""
            added = _joined(before, path, build) or _entry(before, path, workspace, build)
            write_atomic(path, added[0])
            return added[1]
    except (OSError, ValueError) as err:
        raise ConfigError(f"could not add {build.app_id} to {path}: {err}") from None


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)         # let go when the file is closed
        yield


def _field(build: mab.Build) -> str:
    return "android_package" if build.platform is mab.Platform.ANDROID else "ios_bundle"


def _entry(before: str, path: Path, workspace: Workspace, build: mab.Build) -> tuple[str, Added]:
    """apps.toml with a new entry for the app."""
    app_id = _free_id(build, {a.id for a in all_apps(workspace.catalog)})
    text = (f"{before}\n[[app]]\nid = {_q(app_id)}\nname = {_q(build.name or build.app_id)}\n"
            f"{_field(build)} = {_q(build.app_id)}\nframework = {_q(build.framework)}\n"
            f"# added by `journey add` from {_comment(build.source or 'a file')}, version "
            f"{_comment(build.version)}\n")
    app = next(a for a in parse_catalog(text, own=True, where=str(path)) if a.id == app_id)
    return text, Added(app, build, new=True)


def _joined(before: str, path: Path, build: mab.Build) -> tuple[str, Added] | None:
    """apps.toml with the build's package in the entry of the same app on the other
    platform: one with the same name, and no package for this platform yet. None when there
    is no such entry, or it is not written in the usual way (`[[app]]`, a key on a line)."""
    platform, name = Platform(build.platform.value), build.name.strip().casefold()
    apps = parse_catalog(before, own=True, where=str(path))
    at = next((n for n, a in enumerate(apps) if name and a.name.strip().casefold() == name
               and not a.package(platform)), None)
    if at is None:
        return None
    lines = before.splitlines(keepends=True)
    tables = [n for n, line in enumerate(lines) if re.match(r"\s*\[\[\s*app\s*\]\]", line)]
    if len(tables) != len(apps):
        return None
    other = "ios_bundle" if _field(build) == "android_package" else "android_package"
    here = next((n for n in range(tables[at], len(lines))
                 if re.match(rf"\s*{other}\s*=", lines[n])), None)
    if here is None:
        return None
    lines[here] = lines[here].rstrip("\r\n") + "\n"
    lines.insert(here + 1, f"{_field(build)} = {_q(build.app_id)}\n")
    text = "".join(lines)
    joined = (replace(apps[at], android_package=build.app_id) if platform is Platform.ANDROID
              else replace(apps[at], ios_bundle=build.app_id))
    try:                                 # exactly that one change, or none
        if parse_catalog(text, own=True, where=str(path)) != (
                *apps[:at], joined, *apps[at + 1:]):
            return None
    except ConfigError:
        return None
    return text, Added(joined, build, new=False, joined=True)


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

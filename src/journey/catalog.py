"""The apps journey knows about (catalog.toml)."""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from importlib import resources

from journey.errors import ConfigError


class Platform(StrEnum):
    ANDROID = "android"
    IOS = "ios"

    @property
    def label(self) -> str:
        return {"android": "Android", "ios": "iOS"}[self.value]

    @property
    def other(self) -> "Platform":
        return Platform.IOS if self is Platform.ANDROID else Platform.ANDROID


@dataclass(frozen=True, slots=True)
class ScopeRule:
    """A reviewed, app-specific scope rule (see catalog.toml)."""

    pattern: str
    scope: str
    why: str


@dataclass(frozen=True, slots=True)
class App:
    id: str
    name: str
    kind: str
    framework: str
    account: str
    android_package: str
    ios_bundle: str
    android_repo: str
    ios_repo: str
    source_subdir: str = ""
    scope_rule: tuple[ScopeRule, ...] = ()
    sites: tuple[str, ...] = ()

    def package(self, platform: Platform) -> str:
        return self.android_package if platform is Platform.ANDROID else self.ios_bundle

    def repo(self, platform: Platform) -> str:
        return self.android_repo if platform is Platform.ANDROID else self.ios_repo


@cache
def all_apps() -> tuple[App, ...]:
    text = resources.files("journey").joinpath("catalog.toml").read_text(encoding="utf-8")
    apps = []
    for row in tomllib.loads(text)["app"]:
        rules = tuple(ScopeRule(**r) for r in row.pop("scope_rule", ()))
        sites = tuple(row.pop("sites", ()))
        apps.append(App(**row, scope_rule=rules, sites=sites))
    return tuple(apps)


def find_app(key: str) -> App:
    """Look an app up by id, name, Android package or iOS bundle (case-insensitive)."""
    want = key.strip().lower()
    for app in all_apps():
        if want in {app.id, app.name.lower(), app.android_package.lower(), app.ios_bundle.lower()}:
            return app
    known = ", ".join(a.id for a in all_apps())
    raise ConfigError(f"unknown app {key!r}; known apps: {known}")

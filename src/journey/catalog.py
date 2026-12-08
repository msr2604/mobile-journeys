"""The apps journey knows about: the built-in list (catalog.toml) and your own (apps.toml).

Your own apps go in `apps.toml` in the workspace folder (`JOURNEY_HOME`), in the same
format as the built-in list. Only `id`, `name` and one package are needed; an entry with
the id of a built-in app replaces it. A repository may be written as GitHub's
"owner/name", any git URL (https or ssh, a company server included), or a folder on disk;
see mobile_screen_graph.checkout. What an app *is* lives in journey_core.catalog.
"""

from functools import cache
from importlib import resources
from pathlib import Path

from journey_core.catalog import (
    App,
    Framework,
    Platform,
    ScopeRule,
    find_in,
    parse_catalog,
    read_catalog,
)
from journey_core.errors import ConfigError

__all__ = ["App", "Framework", "Platform", "ScopeRule", "all_apps", "find_app", "read_catalog"]


@cache
def _built_in() -> tuple[App, ...]:
    text = resources.files("journey").joinpath("catalog.toml").read_text(encoding="utf-8")
    return parse_catalog(text, own=False, where="catalog.toml")


def all_apps(own: Path | None = None) -> tuple[App, ...]:
    """The built-in apps, then yours from `own` (an apps.toml); yours win on the same id."""
    mine = read_catalog(own) if own is not None else ()
    replaced = {a.id for a in mine}
    return tuple(a for a in _built_in() if a.id not in replaced) + mine


def find_app(key: str, own: Path | None = None) -> App:
    """Look an app up by id, name, Android package or iOS bundle (case-insensitive)."""
    try:
        return find_in(all_apps(own), key)
    except ConfigError as err:
        raise ConfigError(f"{err}. Add your own in apps.toml in the workspace folder "
                          "(see docs/APPS.md)") from err

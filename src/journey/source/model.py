"""What source analysis produces: the app's screens and the paths between them."""

from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any


class Scope(StrEnum):
    IN = "in"                  # a signed-out user can get here: counts for coverage
    SIGN_IN = "sign_in"        # only with an account: out of scope
    INTERNAL = "internal"      # developer or debug screen: users never see it
    UNLINKED = "unlinked"      # the code shows no way in from the app's start
    SAFETY = "safety"          # opens only after a step the guard never takes (paying,
                               # donating, publishing): no walk can reach it
    UNSEEN = "unseen"          # a screen the phone does not name (a Compose destination,
                               # a Flutter route) that draws no words of its own: a walk
                               # that reaches it cannot be counted


@dataclass(slots=True)
class SourceScreen:
    name: str
    kind: str                  # activity, fragment, dialog, compose, view_controller,
    #                            swiftui, flutter
    file: str
    line: int
    scope: Scope = Scope.IN
    why: str = ""              # why it is out of scope, in words a person can check
    texts: list[str] = field(default_factory=list)   # words only this screen draws, for a
    #                                                  screen the phone does not name: how
    #                                                  it is told apart


@dataclass(slots=True)
class SourcePath:
    """Screen `src` can open screen `dst`: the code at `sites` does it."""

    src: str
    dst: str
    sites: list[str] = field(default_factory=list)     # "file:line"
    scope: Scope = Scope.IN
    why: str = ""


@dataclass(slots=True)
class SourceMap:
    app: str
    platform: str
    root: str
    commit: str
    start: str                                  # the screen the app opens on, if known
    screens: list[SourceScreen]
    paths: list[SourcePath]
    notes: list[str] = field(default_factory=list)

    def in_scope_paths(self) -> list[SourcePath]:
        return [p for p in self.paths if p.scope is Scope.IN]

    def summary(self) -> dict[str, int]:
        by_scope = {scope.value: 0 for scope in Scope}
        for s in self.screens:
            by_scope[s.scope.value] += 1
        return {"screens": len(self.screens), "paths": len(self.paths),
                "screens_in_scope": by_scope["in"], "paths_in_scope": len(self.in_scope_paths()),
                "screens_sign_in": by_scope["sign_in"], "screens_internal": by_scope["internal"],
                "screens_unlinked": by_scope["unlinked"], "screens_safety": by_scope["safety"],
                "screens_unseen": by_scope["unseen"]}

    def to_dict(self) -> dict[str, Any]:
        return {"schema": 1, "summary": self.summary(), **asdict(self)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SourceMap":
        return cls(
            app=raw["app"], platform=raw["platform"], root=raw.get("root", ""),
            commit=raw.get("commit", ""), start=raw.get("start", ""),
            screens=[SourceScreen(**{**_known(SourceScreen, s), "scope": Scope(s["scope"])})
                     for s in raw["screens"]],
            paths=[SourcePath(**{**_known(SourcePath, p), "scope": Scope(p["scope"])})
                   for p in raw["paths"]],
            notes=list(raw.get("notes", ())))


def _known(kind: type, raw: dict[str, Any]) -> dict[str, Any]:
    """The fields `kind` has, out of a saved entry: a field a newer journey added is left
    out, so an older journey still reads the file."""
    names = {f.name for f in fields(kind)}
    return {k: v for k, v in raw.items() if k in names}

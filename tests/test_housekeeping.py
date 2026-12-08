"""The repository's own housekeeping: the traffic archive, the package check, and the
version, which is written in four places that must agree."""

import importlib.util
import io
import os
import re
import shutil
import tarfile
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import journey

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / ".github" / "scripts"


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- the traffic archive ----------------------------------------------------------------------
def test_traffic_days_are_added_and_a_newer_number_replaces_an_older_one(
        tmp_path: Path) -> None:
    traffic = script("traffic")
    answer = {"count": 9, "uniques": 4, "views": [
        {"timestamp": "2026-11-27T00:00:00Z", "count": 5, "uniques": 2},
        {"timestamp": "2026-11-28T00:00:00Z", "count": 4, "uniques": 2}]}
    first = traffic.parse(answer, "views")
    assert first == {"2026-11-27": (5, 2), "2026-11-28": (4, 2)}
    path = tmp_path / "views.csv"
    traffic.write(path, first)
    assert path.read_text() == "date,count,uniques\n2026-11-27,5,2\n2026-11-28,4,2\n"
    later = {"2026-11-28": (11, 6), "2026-11-29": (3, 1)}    # the 28th had still been growing
    kept = traffic.merge(traffic.read(path), later)
    assert kept == {"2026-11-27": (5, 2), "2026-11-28": (11, 6), "2026-11-29": (3, 1)}
    assert list(kept) == sorted(kept)                        # in date order, whatever came first
    assert traffic.read(tmp_path / "missing.csv") == {}
    assert traffic.parse({"message": "Not Found"}, "views") == {}


def test_a_token_github_turns_away_says_what_to_fix_not_a_traceback(
        monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    traffic = script("traffic")
    monkeypatch.setenv("TRAFFIC_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/name")

    def not_found(repo: str, kind: str, token: str) -> None:
        raise traffic.urllib.error.HTTPError("u", 404, "Not Found", {}, None)

    monkeypatch.setattr(traffic, "fetch", not_found)
    assert traffic.main(["traffic.py", str(tmp_path)]) == 1
    said = capsys.readouterr().err
    assert "cannot read the traffic of owner/name" in said
    assert "Administration" in said


def test_the_traffic_script_does_nothing_without_a_token(monkeypatch: Any,
                                                         tmp_path: Path) -> None:
    traffic = script("traffic")
    monkeypatch.delenv("TRAFFIC_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/name")
    assert traffic.main(["traffic.py", str(tmp_path)]) == 2
    assert list(tmp_path.iterdir()) == []


NETWORK = re.compile(r"^\s*(?:import|from)\s+(urllib\.request|http\.client|requests|httpx|"
                     r"aiohttp|socket|anthropic)\b", re.MULTILINE)


def test_the_tool_itself_reports_its_use_nowhere_of_its_own() -> None:
    """Traffic is read from GitHub about the repository. Within journey, the one part that
    reaches out over the network is telemetry's sender, which sends only to the address a
    person set (docs/TELEMETRY.md): it holds no address of its own. (Reading public pages
    is the finder's job and calling a model the core's; each lives in its own package.)"""
    source = ROOT / "src" / "journey"
    callers = {path.relative_to(source).as_posix() for path in source.rglob("*.py")
               if NETWORK.search(path.read_text(encoding="utf-8"))}
    assert callers, "the rule sees real imports"
    assert {c.split("/")[0] for c in callers} <= {"telemetry"}, callers
    assert {c for c in callers if c.startswith("telemetry/")} == {"telemetry/otel.py"}
    for path in (source / "telemetry").rglob("*.py"):
        assert not re.search(r"https?://(?!127\.0\.0\.1)[\w.-]+",
                             path.read_text(encoding="utf-8")), path.name


# ---- the package check --------------------------------------------------------------------------
def build(folder: Path, wheel_files: list[str], source_files: list[str],
          entry: str = "[console_scripts]\njourney = journey.cli:main\n") -> None:
    info = "mobile_journeys-0.1.0.dist-info"
    with zipfile.ZipFile(folder / "mobile_journeys-0.1.0-py3-none-any.whl", "w") as wheel:
        for name in wheel_files:
            wheel.writestr(name, "")
        wheel.writestr(f"{info}/entry_points.txt", entry)
    with tarfile.open(folder / "mobile_journeys-0.1.0.tar.gz", "w:gz") as source:
        for name in source_files:
            source.addfile(tarfile.TarInfo(f"mobile_journeys-0.1.0/{name}"), io.BytesIO())


def test_a_package_missing_what_a_user_needs_is_caught(tmp_path: Path) -> None:
    check = script("check_package")
    info = "mobile_journeys-0.1.0.dist-info"
    whole = [*check.IN_WHEEL, f"{info}/METADATA", f"{info}/licenses/LICENSE",
             f"{info}/licenses/NOTICE"]
    assert check.check(tmp_path) != []                       # nothing built at all
    good = tmp_path / "good"
    good.mkdir()
    build(good, whole, list(check.IN_SOURCE))
    assert check.check(good) == []
    bad = tmp_path / "bad"
    bad.mkdir()
    build(bad, [n for n in whole if "catalog.toml" not in n and "NOTICE" not in n],
          ["pyproject.toml"], entry="")
    problems = check.check(bad)
    assert "the wheel has no journey/catalog.toml" in problems
    assert "the wheel has no NOTICE" in problems             # the credit travels with every copy
    assert "the wheel does not install the `journey` command" in problems
    assert "the source archive has no LICENSE" in problems


# ---- the version --------------------------------------------------------------------------------
def test_the_version_is_the_same_everywhere_it_is_written() -> None:
    version = journey.__version__
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert re.search(r"^version: (.+)$", cff, re.MULTILINE).group(1) == version  # type: ignore[union-attr]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    newest = re.search(r"^## (?!Unreleased)(\S+)", changelog, re.MULTILINE)  # may sit under it
    assert newest is not None
    assert newest.group(1) == version                        # the newest section is this version
    assert "release.yml" in (ROOT / "RELEASING.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    cited = re.search(r"^\s*version\s*=\s*\{(.+)\}", readme, re.MULTILINE)
    assert cited is not None
    assert cited.group(1) == version                         # the entry people copy to cite it


def test_the_workflows_name_what_the_documents_tell_a_maintainer_to_set_up() -> None:
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    traffic = (ROOT / ".github/workflows/traffic.yml").read_text(encoding="utf-8")
    guide = (ROOT / "RELEASING.md").read_text(encoding="utf-8")
    assert "environment: pypi" in release
    assert "id-token: write" in release
    assert "password" not in release.replace("No password", "")   # nothing is stored
    assert "secrets.TRAFFIC_TOKEN" in traffic
    # what is published cannot be taken back: the released commit is tested first, and the
    # action that publishes is named by a commit, not by a tag or branch that can move
    assert re.search(r"build:\n\s+needs: check\n", release)
    for step in ("ruff check", "mypy", "pytest"):
        assert step in release, step
    publish = re.search(r"uses: pypa/gh-action-pypi-publish@(\S+)", release)
    assert publish is not None
    assert re.fullmatch(r"[0-9a-f]{40}", publish.group(1)), publish.group(1)
    # the token goes to the steps that use it, not to every step of the job
    job_env = re.search(r"runs-on: \S+\n\s+env:", traffic)
    assert job_env is None
    for named in ("`pypi`", "`release.yml`", "`TRAFFIC_TOKEN`", "Administration: Read-only"):
        assert named in guide, named


def test_every_action_a_workflow_uses_is_named_by_its_commit() -> None:
    """A tag can be moved to other code; a commit cannot. The version stays in a comment."""
    used = []
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for line in workflow.read_text(encoding="utf-8").splitlines():
            found = re.search(r"\buses:\s*([^\s#]+)", line)
            if found:
                used.append(found.group(1))
                action, _, ref = found.group(1).partition("@")
                assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{workflow.name}: {action}@{ref}"
    assert len(used) >= 10


def test_no_checkout_keeps_the_token_and_the_release_build_tools_are_pinned() -> None:
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = workflow.read_text(encoding="utf-8")
        for found in re.finditer(r"uses: actions/checkout@.*\n((?:[ ]{8,}.*\n)*)", text):
            assert "persist-credentials: false" in found.group(1), workflow.name
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert re.search(r'pip install "build==[\d.]+(post\d+)?"', release)
    assert re.search(r"setuptools==[\d.]+", release)


def test_the_package_check_asks_for_every_file_of_the_dashboard_page() -> None:
    """The page is put together from all of them: one missing from the wheel breaks
    `journey serve`, and the tests (which run on the source tree) would not notice."""
    wanted = set(script("check_package").PAGE_FILES)
    there = {f"journey/live/web/{p.name}" for p in (ROOT / "src/journey/live/web").iterdir()}
    assert wanted == there
    assert len(wanted) >= 7


def test_on_ci_nothing_is_quietly_skipped() -> None:
    """The page's tests need Node and the picture tests need Pillow; without them they are
    skipped, which is right on a laptop. On CI a skip would be a green run that tested
    less than it says, so there both must be present."""
    if not os.environ.get("CI"):
        pytest.skip("only on CI")
    assert shutil.which("node"), "Node is missing: the dashboard's tests would be skipped"
    assert importlib.util.find_spec("PIL"), "Pillow is missing: the picture tests would be skipped"

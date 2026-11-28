"""The repository's own housekeeping: the traffic archive, the package check, and the
version, which is written in three places that must agree."""

import importlib.util
import io
import re
import tarfile
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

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


def test_the_traffic_script_does_nothing_without_a_token(monkeypatch: Any,
                                                         tmp_path: Path) -> None:
    traffic = script("traffic")
    monkeypatch.delenv("TRAFFIC_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/name")
    assert traffic.main(["traffic.py", str(tmp_path)]) == 2
    assert list(tmp_path.iterdir()) == []


NETWORK = re.compile(r"^\s*(?:import|from)\s+(urllib\.request|http\.client|requests|httpx|"
                     r"aiohttp|socket|anthropic)\b", re.MULTILINE)


def test_the_tool_itself_reports_nothing_about_its_use() -> None:
    """Traffic is read from GitHub about the repository. journey has no usage tracking: the
    only parts that reach out over the network are research (reading public pages) and
    the model backend."""
    source = ROOT / "src" / "journey"
    callers = {path.relative_to(source).parts[0] for path in source.rglob("*.py")
               if NETWORK.search(path.read_text(encoding="utf-8"))}
    assert "research" in callers                             # the rule sees real imports
    assert callers <= {"research", "llm"}, callers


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
    newest = re.search(r"^## (\S+)", changelog, re.MULTILINE)
    assert newest is not None
    assert newest.group(1) == version                        # the newest section is this version
    assert "release.yml" in (ROOT / "RELEASING.md").read_text(encoding="utf-8")


def test_the_workflows_name_what_the_documents_tell_a_maintainer_to_set_up() -> None:
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    traffic = (ROOT / ".github/workflows/traffic.yml").read_text(encoding="utf-8")
    guide = (ROOT / "RELEASING.md").read_text(encoding="utf-8")
    assert "environment: pypi" in release
    assert "id-token: write" in release
    assert "password" not in release.replace("No password", "")   # nothing is stored
    assert "secrets.TRAFFIC_TOKEN" in traffic
    for named in ("`pypi`", "`release.yml`", "`TRAFFIC_TOKEN`", "Administration: Read-only"):
        assert named in guide, named

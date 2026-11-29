"""Check a built package before it is published.

    python check_package.py dist

Looks at the wheel and the source archive in the folder and fails when something a user
needs is missing: the command, the built-in app list, the dashboard's page, the licence
and the credit. Run by CI on every push and by the release workflow.

Standard library only.
"""

import sys
import tarfile
import zipfile
from pathlib import Path

# every file of the dashboard's page: it is put together from all of them, and one that
# is missing breaks `journey serve` and the report. Read from the source tree, so a file
# added to the page is asked for here without anyone remembering to.
WEB = Path(__file__).resolve().parents[2] / "src" / "journey" / "live" / "web"
PAGE_FILES = tuple(f"journey/live/web/{p.name}" for p in sorted(WEB.glob("*")) if p.is_file())
IN_WHEEL = ("journey/__init__.py", "journey/cli.py", "journey/catalog.toml", *PAGE_FILES)
IN_METADATA = ("LICENSE", "NOTICE", "entry_points.txt", "METADATA")
IN_SOURCE = ("pyproject.toml", "README.md", "LICENSE", "NOTICE", "src/journey/cli.py")


def missing(names: list[str], wanted: tuple[str, ...]) -> list[str]:
    """The wanted files that no name in the archive ends with."""
    return [w for w in wanted if not any(n == w or n.endswith("/" + w) for n in names)]


def check(folder: Path) -> list[str]:
    """What is wrong with the packages in `folder` ([] when nothing is)."""
    wheels, sources = sorted(folder.glob("*.whl")), sorted(folder.glob("*.tar.gz"))
    problems = []
    if len(wheels) != 1 or len(sources) != 1:
        return [f"expected one wheel and one source archive in {folder}, found "
                f"{len(wheels)} and {len(sources)}"]
    with zipfile.ZipFile(wheels[0]) as wheel:
        names = wheel.namelist()
        problems += [f"the wheel has no {w}" for w in missing(names, IN_WHEEL + IN_METADATA)]
        entry = next((n for n in names if n.endswith("entry_points.txt")), "")
        if entry and "journey = journey.cli:main" not in wheel.read(entry).decode():
            problems.append("the wheel does not install the `journey` command")
    with tarfile.open(sources[0]) as source:
        problems += [f"the source archive has no {w}"
                     for w in missing(source.getnames(), IN_SOURCE)]
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_package.py FOLDER", file=sys.stderr)
        return 2
    problems = check(Path(argv[1]))
    for problem in problems:
        print(f"package: {problem}", file=sys.stderr)
    if not problems:
        print("package: the wheel and the source archive have what a user needs")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

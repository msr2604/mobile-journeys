"""Write a new version everywhere it is written, in one go: the package, CITATION.cff
(with today's date), the citation in README.md, and a CHANGELOG heading (the
Unreleased one, if there is one). Run it, fill in the CHANGELOG, and commit all of it
together, so no commit on main has the version in one place and not another.

    python .github/scripts/bump.py 0.2.2"""

import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# a new version has no DOI of its own until Zenodo archives its release: until then it is
# cited by the all-versions DOI, never by the DOI of the version before
ALL_VERSIONS = "10.5281/zenodo.24921515"
VERSION = re.compile(r"\d+\.\d+\.\d+")


def sub(path: Path, pattern: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    changed, n = re.subn(pattern, new, text, count=1, flags=re.MULTILINE)
    if n != 1:
        raise SystemExit(f"{path.name}: no line matches {pattern!r}")
    path.write_text(changed, encoding="utf-8")


def main(version: str) -> int:
    if not VERSION.fullmatch(version):
        print(f"not a version: {version!r} (for example 0.2.2)", file=sys.stderr)
        return 2
    today = datetime.now(UTC).date().isoformat()
    sub(ROOT / "src/journey/__init__.py", r'^__version__ = ".*"$', f'__version__ = "{version}"')
    sub(ROOT / "CITATION.cff", r"^version: .*$", f"version: {version}")
    sub(ROOT / "CITATION.cff", r"^date-released: .*$", f"date-released: {today}")
    sub(ROOT / "README.md", r"^(\s*version\s*=\s*)\{.*\}", rf"\g<1>{{{version}}}")
    sub(ROOT / "CITATION.cff", r"^doi: .*$", f"doi: {ALL_VERSIONS}")
    sub(ROOT / "README.md", r"^(\s*doi\s*=\s*)\{.*\}", rf"\g<1>{{{ALL_VERSIONS}}}")
    changelog = ROOT / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    if not re.search(rf"^## {re.escape(version)}\b", text, re.MULTILINE):
        if "\n## Unreleased\n" in text:       # what was gathered there is this version
            text = text.replace("\n## Unreleased\n", f"\n## {version} ({today})\n", 1)
        else:
            text = text.replace("# Changelog\n", f"# Changelog\n\n## {version} ({today})\n", 1)
        changelog.write_text(text, encoding="utf-8")
    print(f"{version} written; fill in CHANGELOG.md, run `make check`, commit it all at once")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))

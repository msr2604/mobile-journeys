"""Print pip constraints that hold each sister package at the lowest version journey allows.

CI installs once with these and once without (the latest the pins allow), so a release
of a sister package that journey's tests do not agree with shows up as a red job, and so
does a lower bound that is no longer true."""

import re
import sys
import tomllib
from pathlib import Path

SISTERS = re.compile(r"^(mobile-[a-z0-9-]+)\s*>=\s*([0-9][0-9.]*)")


def main(pyproject: Path) -> int:
    deps = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["dependencies"]
    lines = [f"{m.group(1)}=={m.group(2)}" for d in deps if (m := SISTERS.match(d))]
    if not lines:
        print("no sister packages found in the dependencies", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else "pyproject.toml")))

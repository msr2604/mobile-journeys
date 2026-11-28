"""Getting the app's source: a folder you point at, or a shallow clone of its repository.

When the installed app's version is known, the clone is taken at the tag that matches it,
so the code that is counted is the code that is running.
"""

import re
import subprocess
from pathlib import Path

from journey.errors import ConfigError


def git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if done.returncode:
        raise ConfigError(f"git {' '.join(args)}: {done.stderr.strip()[:300]}")
    return done.stdout


def match_tag(tags: list[str], version: str) -> str | None:
    """The tag whose name holds `version` as a whole token; the shortest one wins."""
    if not version or not re.search(r"\d", version):
        return None
    token = re.compile(rf"(?<![\w.]){re.escape(version)}(?![\w])")
    hits = [t for t in tags if token.search(t.split("/")[-1].lstrip("vV")) or token.search(t)]
    return min(hits, key=len) if hits else None


def commit_of(root: Path) -> str:
    try:
        return git("rev-parse", "--short=12", "HEAD", cwd=root).strip()
    except ConfigError:
        return ""


def ensure_checkout(repo: str, dest: Path, version: str = "", explicit: Path | None = None) -> Path:
    """The folder holding `repo`'s source: `explicit` if given, an existing checkout at
    `dest`, else a new shallow clone (at the tag matching `version` when there is one)."""
    if explicit is not None:
        if not explicit.is_dir():
            raise ConfigError(f"source folder {explicit} does not exist")
        return explicit
    if dest.is_dir() and any(dest.iterdir()):
        return dest
    url = f"https://github.com/{repo}.git"
    tags = [line.split("refs/tags/")[1] for line in git("ls-remote", "--tags", url).splitlines()
            if "refs/tags/" in line and not line.endswith("^{}")]
    tag = match_tag(tags, version)
    dest.parent.mkdir(parents=True, exist_ok=True)
    branch = ["--branch", tag] if tag else []
    git("clone", "-q", "--depth", "1", *branch, url, str(dest))
    return dest

"""Getting the app's source: a folder you point at, or a shallow clone of its repository.

A repository may be given as:

- GitHub's short form, "owner/name"
- any git URL: https://git.example.com/team/app.git, ssh://..., or git@host:team/app.git,
  so a private or company server works as well as a public one
- a folder on disk ("/path/to/app", "~/code/app", "./app"), which is read where it is

Private repositories use your own git sign-in (SSH keys, a credential helper, `gh auth`):
journey never asks for, stores or passes on a password or token. git is told never to
stop and ask, so a missing sign-in fails at once with a message instead of hanging, and a
token written inside a URL is masked in every message.

The source is read on this machine only. Nothing of it is sent to a model: research never
reads it, and the explorer never sees the screen map counted from it.

When the installed app's version is known, the clone is taken at the tag that matches it,
so the code that is counted is the code that is running.
"""

import os
import re
import subprocess
from pathlib import Path

from journey.errors import ConfigError

SHORT_RX = re.compile(r"^[\w.-]+/[\w.-]+$")             # owner/name
SCP_RX = re.compile(r"^[\w.-]+@[\w.-]+:")               # git@host:team/app.git


def git(*args: str, cwd: Path | None = None) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}     # never stop to ask for a password
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          check=False, env=env)
    if done.returncode:
        raise ConfigError(mask(f"git {' '.join(args)}: {done.stderr.strip()[:300]}"))
    return done.stdout


def mask(text: str) -> str:
    """`text` with any user name or token written into a URL replaced by ***."""
    return re.sub(r"(://)[^/@\s]+@", r"\1***@", text)


def local_folder(repo: str) -> Path | None:
    """The folder `repo` names, when it is a path rather than a repository address."""
    if repo.startswith(("/", "~", "./", "../")) or repo.startswith("file://"):
        return Path(repo.removeprefix("file://")).expanduser()
    return None


def clone_url(repo: str) -> str:
    """The address git clones `repo` from."""
    if "://" in repo or SCP_RX.match(repo):
        return repo
    if SHORT_RX.match(repo):
        return f"https://github.com/{repo}.git"
    raise ConfigError(f"cannot tell where to get the source from {mask(repo)!r}: use "
                      "owner/name (GitHub), a git URL, or a folder path")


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
    explicit = explicit if explicit is not None else local_folder(repo)
    if explicit is not None:
        if not explicit.is_dir():
            raise ConfigError(f"source folder {explicit} does not exist")
        return explicit
    if dest.is_dir() and any(dest.iterdir()):
        return dest
    url = clone_url(repo)
    try:
        listing = git("ls-remote", "--tags", url)
    except ConfigError as err:
        raise ConfigError(f"could not reach {mask(url)}. Check that `git clone {mask(url)}` "
                          "works for you: journey uses your own git sign-in. "
                          f"({err})") from err
    tags = [line.split("refs/tags/")[1] for line in listing.splitlines()
            if "refs/tags/" in line and not line.endswith("^{}")]
    tag = match_tag(tags, version)
    dest.parent.mkdir(parents=True, exist_ok=True)
    branch = ["--branch", tag] if tag else []
    git("clone", "-q", "--depth", "1", *branch, url, str(dest))
    return dest

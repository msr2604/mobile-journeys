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
so the code that is counted is the code that is running. An existing clone is moved to
that tag too; when no tag matches, that is said, never passed over in silence.
"""

import logging
import os
import re
import subprocess
from pathlib import Path

from journey.errors import ConfigError

log = logging.getLogger(__name__)

SCHEME_RX = re.compile(r"^[a-z][a-z0-9+.-]*://")        # https://, ssh://, git+ssh://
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
    """The address git clones `repo` from. Never something git could read as an option
    or as a command to run (`-u...`, `ext::...`)."""
    if repo.startswith("-"):
        raise ConfigError(f"{mask(repo)!r} is not a repository address")
    if SCHEME_RX.match(repo) or SCP_RX.match(repo):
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


def changed_files(folder: Path, between: str) -> tuple[list[str], str]:
    """The files that differ between two versions (`A..B`, as `git diff` takes it) in the
    repository that holds `folder`, relative to the repository's top; and where `folder`
    sits in it ("" at the top). Read only: nothing is fetched, checked out or changed."""
    if not between.strip() or between.startswith("-"):
        raise ConfigError(f"{between!r} is not two versions: give them as A..B")
    try:
        where = git("rev-parse", "--show-prefix", cwd=folder).strip().rstrip("/")
        listed = git("diff", "--name-only", "--no-relative", between, "--", cwd=folder)
    except (ConfigError, OSError) as err:
        raise ConfigError(f"could not compare {between} in {folder}: {err}. A clone journey "
                          "made holds one version only: fetch the ones you name there "
                          "yourself, or give the files with --files") from err
    return [line for line in listed.splitlines() if line.strip()], where


def ensure_checkout(repo: str, dest: Path, version: str = "", explicit: Path | None = None) -> Path:
    """The folder holding `repo`'s source: `explicit` if given, an existing checkout at
    `dest`, else a new shallow clone (at the tag matching `version` when there is one)."""
    explicit = explicit if explicit is not None else local_folder(repo)
    if explicit is not None:
        if not explicit.is_dir():
            raise ConfigError(f"source folder {explicit} does not exist")
        return explicit
    url = clone_url(repo)
    if dest.is_dir() and any(dest.iterdir()):
        if version:
            _move_to(dest, url, version)
        return dest
    tag = match_tag(_remote_tags(url), version)
    if version and tag is None:
        log.warning("no tag of %s matches version %s: reading its default branch, which "
                    "may not be the code of the installed app", mask(url), version)
    dest.parent.mkdir(parents=True, exist_ok=True)
    branch = [f"--branch={tag}"] if tag else []
    git("clone", "-q", "--depth", "1", *branch, "--", url, str(dest))
    return dest


def _remote_tags(url: str) -> list[str]:
    try:
        listing = git("ls-remote", "--tags", "--", url)
    except ConfigError as err:
        raise ConfigError(f"could not reach {mask(url)}. Check that `git clone {mask(url)}` "
                          "works for you: journey uses your own git sign-in. "
                          f"({err})") from err
    return [line.split("refs/tags/")[1] for line in listing.splitlines()
            if "refs/tags/" in line and not line.endswith("^{}")]


def _move_to(dest: Path, url: str, version: str) -> None:
    """Put the existing clone at `dest` on the tag matching `version`. When that cannot be
    done, the clone is left as it is and the reason is said."""
    try:
        here = git("tag", "--points-at", "HEAD", cwd=dest).split()
        if match_tag(here, version):
            return
        tag = match_tag(_remote_tags(url), version)
        if tag is None:
            log.warning("no tag of %s matches version %s: reading the existing clone as "
                        "it is (%s)", mask(url), version, commit_of(dest) or "version unknown")
            return
        git("fetch", "-q", "--depth", "1", "origin", f"refs/tags/{tag}:refs/tags/{tag}",
            cwd=dest)
        git("checkout", "-q", "--detach", f"refs/tags/{tag}", cwd=dest)
    except ConfigError as err:
        log.warning("could not move the existing clone to version %s: reading it as it is "
                    "(%s). %s", version, commit_of(dest) or "version unknown", err)

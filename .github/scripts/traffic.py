"""Keep the repository's traffic numbers.

GitHub shows how often a repository was viewed and cloned, but only for the last 14
days. This script asks GitHub for those days and adds them to two small CSV files, so the
numbers are still there later. It is run once a day by `.github/workflows/traffic.yml`,
which keeps the files on a branch of their own (`traffic`), away from the code.

    python traffic.py FOLDER

It reads the token from TRAFFIC_TOKEN and the repository ("owner/name") from
GITHUB_REPOSITORY, and writes FOLDER/views.csv and FOLDER/clones.csv (date, count,
uniques). A day that is already in a file is replaced by GitHub's newer number for it,
because the current day's count is still growing when it is first read.

Standard library only. This is about the repository on GitHub; the journey tool itself
collects and sends nothing.
"""

import csv
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/{repo}/traffic/{kind}?per=day"
KINDS = ("views", "clones")
HEADER = ("date", "count", "uniques")
Rows = dict[str, tuple[int, int]]            # date -> (count, uniques)


def merge(old: Rows, new: Rows) -> Rows:
    """Every day either has, in date order; GitHub's newer number wins for a day in both."""
    return dict(sorted({**old, **new}.items()))


def parse(payload: dict[str, object], kind: str) -> Rows:
    """The days in one answer of the traffic API ({"views": [{"timestamp": ..}, ..]})."""
    days = payload.get(kind)
    rows: Rows = {}
    for day in days if isinstance(days, list) else []:
        rows[str(day["timestamp"])[:10]] = (int(day["count"]), int(day["uniques"]))
    return rows


def read(path: Path) -> Rows:
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["date"]: (int(row["count"]), int(row["uniques"]))
                for row in csv.DictReader(handle)}


def write(path: Path, rows: Rows) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows((day, count, uniques) for day, (count, uniques) in rows.items())


def fetch(repo: str, kind: str, token: str) -> dict[str, object]:
    request = urllib.request.Request(API.format(repo=repo, kind=kind), headers={  # noqa: S310
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "traffic-archive"})
    with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
        data: dict[str, object] = json.load(reply)
    return data


def refused(code: int, repo: str) -> str:
    """What to fix when GitHub turns the token away, said once instead of a traceback."""
    if code in (401, 403, 404):    # GitHub answers 404 for a repository a token cannot see
        return (f"::error::TRAFFIC_TOKEN cannot read the traffic of {repo} (HTTP {code}). "
                "Check that the token has not expired, that its repository access includes "
                "this repository, and that it has 'Administration: Read-only' (RELEASING.md).")
    return f"::error::GitHub answered HTTP {code} when asked for the traffic of {repo}"


def main(argv: list[str]) -> int:
    token, repo = os.environ.get("TRAFFIC_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", "")
    if len(argv) != 2 or not token or not repo:
        print("usage: TRAFFIC_TOKEN=... GITHUB_REPOSITORY=owner/name traffic.py FOLDER",
              file=sys.stderr)
        return 2
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for kind in KINDS:
        path = folder / f"{kind}.csv"
        try:
            answer = fetch(repo, kind, token)
        except urllib.error.HTTPError as error:
            print(refused(error.code, repo), file=sys.stderr)
            return 1
        rows = merge(read(path), parse(answer, kind))
        write(path, rows)
        print(f"{kind}: {len(rows)} days kept")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""The documents stay true: links lead somewhere, the commands and files they name exist,
every part has its own README, and the top-level README stays short."""

import ast
import importlib
import importlib.util
import re
from pathlib import Path

import pytest
from a11y_lens import modules

from journey.cli import STAGES, build_parser

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "journey"
PAGES = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *SOURCE.glob("*/README.md"),
                *(ROOT / ".github").glob("*.md")])
README_LIMIT = 150                   # lines; details belong under docs/
PART_README_LIMIT = 90
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
COMMAND = re.compile(r"journey ([a-z][a-z-]*)")
# words that follow "journey" inside code without being a command
NOT_COMMANDS = {"list"}


def text_of(page: Path) -> str:
    return page.read_text(encoding="utf-8")


def anchors(page: Path) -> set[str]:
    """The link targets GitHub makes from a page's headings."""
    found = set()
    for line in re.sub(r"```.*?```", "", text_of(page), flags=re.S).splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            title = re.sub(r"[`*_]|\[([^\]]*)\]\([^)]*\)", r"\1", title)
            found.add(re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title)))
    return found


def test_there_are_pages_to_check() -> None:
    names = {p.relative_to(ROOT).as_posix() for p in PAGES}
    assert {"README.md", "docs/GETTING_STARTED.md", "docs/MODULES.md",
            "src/journey/builder/README.md"} <= names


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_link_leads_somewhere(page: Path) -> None:
    prose = re.sub(r"```.*?```", "", text_of(page), flags=re.S)
    for target in LINK.findall(prose):
        if re.match(r"[a-z]+:", target):
            continue                                         # a web address or a mail link
        path, _, anchor = target.partition("#")
        there = (page.parent / path).resolve() if path else page
        assert there.exists(), f"{page.name}: {target} leads nowhere"
        if anchor and there.suffix == ".md":
            assert anchor in anchors(there), \
                f"{page.name}: no heading for #{anchor} in {there.name}"


REPO = "https://github.com/msr2604/mobile-journeys"
OWN = re.compile(re.escape(REPO) + r"/blob/main/([^)#\s]+)"
                 r"|https://raw\.githubusercontent\.com/msr2604/mobile-journeys/main/([^)\s]+)")


def test_the_readme_works_where_it_is_shown_off_github_too() -> None:
    """The README is the package's page on PyPI, which cannot follow a link like
    docs/COMMANDS.md, show a picture by its path in the repository, or draw a diagram from
    text. So every link in it is a full address, every picture is fetched by one, and each
    of those leads to a file that is here."""
    readme = text_of(ROOT / "README.md")
    prose = re.sub(r"```.*?```", "", readme, flags=re.S)
    relative = [t for t in LINK.findall(prose) if not re.match(r"[a-z]+:|#", t)]
    assert relative == [], f"the README links by path: {relative}"
    assert "```mermaid" not in readme, "PyPI shows a mermaid diagram as code: use a picture"
    own = [a or b for a, b in OWN.findall(readme)]
    assert own, "the README links nothing of its own"
    for path in own:
        assert (ROOT / path).exists(), f"the README links {path}, which is not here"


def test_every_command_the_documents_name_exists() -> None:
    parser = build_parser()
    known = set(next(a for a in parser._actions if a.dest == "command").choices)
    named: dict[str, str] = {}
    for page in PAGES:
        for code in CODE.findall(text_of(page)):
            for line in code.strip("`").splitlines():        # a command starts its line
                found = COMMAND.match(line.strip())
                if found:
                    named.setdefault(found.group(1), page.name)
    unknown = {c: page for c, page in named.items() if c not in known | NOT_COMMANDS}
    assert not unknown, f"documents name commands that do not exist: {unknown}"
    assert {"run", "build", "use", "snapshot", "score", "serve"} <= set(named)   # and it looks


def commands_shown() -> list[tuple[str, str, str]]:
    """Every command line the documents show: (page, command, the line without its comment)."""
    found = []
    for page in PAGES:
        for code in CODE.findall(text_of(page)):
            for line in code.strip("`").splitlines():
                shown = COMMAND.match(line.strip())
                if shown:
                    found.append((page.name, shown.group(1), line.strip().split("  #")[0]))
    return found


def test_every_flag_the_documents_show_belongs_to_its_command() -> None:
    commands = next(a for a in build_parser()._actions if a.dest == "command").choices
    checked = 0
    for page, command, line in commands_shown():
        if command not in commands:
            continue
        known = {flag for action in commands[command]._actions for flag in action.option_strings}
        for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]*", line):
            assert flag in known, f"{page}: `{line}` uses {flag}, which `journey {command}` lacks"
            checked += 1
    assert checked > 20                                      # and it looks


def test_every_pick_the_documents_show_after_with_can_be_picked() -> None:
    checked = 0
    made_up = {"crowding"}           # the module docs/WRITING_A_MODULE.md builds as its example
    for page, command, line in commands_shown():
        shown = re.search(r"--with[ =]([\w:,.=-]+)", line)
        if command != "build" or shown is None or page == "CHANGELOG.md":   # history stands
            continue
        names = [n for n in shown.group(1).split(",")
                 if n and n not in STAGES and n not in made_up
                 and not re.search(r"[A-Z]", n)]                            # CODE, MODULE
        if names:
            modules.picks(",".join(names))       # raises on a name that cannot be picked
            checked += 1
    assert checked > 5


def test_every_module_the_documents_show_can_be_picked() -> None:
    table = text_of(ROOT / "docs" / "MODULES.md")
    for module in modules.ALL:
        assert f"`{module.key}" in table, f"docs/MODULES.md does not list {module.key}"
    for removed in ("motion:plain", "colours:high-contrast", "journey access"):
        for page in PAGES:
            if page.name != "CHANGELOG.md":
                assert removed not in text_of(page), f"{page.name} still names {removed}"


def test_every_part_has_its_own_short_readme() -> None:
    parts = sorted(p for p in SOURCE.iterdir() if p.is_dir() and (p / "__init__.py").exists())
    assert len(parts) >= 6           # the rest grew into packages of their own
    for part in parts:
        readme = part / "README.md"
        assert readme.exists(), f"{part.name} has no README.md"
        text = text_of(readme)
        assert text.startswith(f"# {part.name}\n"), part.name
        for heading in ("## Use it alone", "## Inside"):
            assert heading in text, f"{part.name}/README.md has no '{heading}'"
        assert len(text.splitlines()) <= PART_README_LIMIT, f"{part.name}/README.md is too long"
        inside = text[text.index("## Inside"):]
        for file in re.findall(r"`([\w/]+\.(?:py|js)|\w+/)`", inside):
            assert (part / file).exists() or (part / "web" / file).exists(), \
                f"{part.name}/README.md names {file}, which is not there"


# parts that are one file, with no folder for a README: their docstring says it instead
SINGLE_FILE_PARTS = ("score.py", "activity.py", "source.py")
PART_ROWS = ("Takes in", "Gives back", "Depends on")


def test_every_part_says_what_it_takes_gives_and_depends_on() -> None:
    parts = [p / "README.md" for p in SOURCE.iterdir() if (p / "__init__.py").exists()]
    for readme in parts:
        for row in PART_ROWS:
            assert f"| **{row}** |" in text_of(readme), f"{readme.parent.name}: no '{row}' row"
    for name in SINGLE_FILE_PARTS:
        said = ast.get_docstring(ast.parse(text_of(SOURCE / name))) or ""
        for row in PART_ROWS:
            assert re.search(rf"^{row}: ", said, re.M), f"{name}: no '{row}:' in its docstring"


def test_the_readme_stays_short_and_the_docs_index_links_every_part_and_page() -> None:
    readme = text_of(ROOT / "README.md")
    assert len(readme.splitlines()) <= README_LIMIT, "the README has grown: move detail to docs/"
    assert "docs/README.md" in readme, "the README does not link the documentation index"
    index = text_of(ROOT / "docs" / "README.md")
    for part in SOURCE.iterdir():
        if part.is_dir() and (part / "README.md").exists():
            assert f"src/journey/{part.name}/README.md" in index, \
                f"docs/README.md does not link {part.name}"
    for page in (ROOT / "docs").glob("*.md"):
        if page.name != "README.md":
            assert f"]({page.name}" in index, f"docs/README.md does not link {page.name}"


def test_the_pictures_the_documents_show_are_there() -> None:
    for page in PAGES:
        for picture in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text_of(page)):
            if re.match(r"[a-z]+:", picture):
                continue                                     # a badge served from the web
            assert (page.parent / picture).resolve().exists(), f"{page.name}: {picture}"
            assert re.search(rf"!\[[^\]]{{15,}}\]\({re.escape(picture)}\)", text_of(page)), \
                f"{page.name}: {picture} needs words that say what it shows"


# ---- names of files and modules in the docs ------------------------------------------
# Pages that describe the code as it is now (the changelog is history: it keeps old names).
CODE_PAGES = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
              *sorted((ROOT / "docs").glob("*.md"))]
PACKAGES = ("journey", "journey_core", "journey_finder", "journey_walker", "a11y_lens",
            "mobile_screen_graph")
# a path with a folder in it; a bare "book.py" is read with the folder its sentence names
FILE_NAME = re.compile(r"`((?:[\w.-]+/)+[\w-]+\.py)`")
EXAMPLES = {"crowding/__init__.py"}      # the module WRITING_A_MODULE.md has you write
# TELEMETRY.md's metric names ("journey.run.moves") are names of numbers, not modules
MODULE_NAME = re.compile(r"`((?:" + "|".join(PACKAGES) + r")(?:\.\w+)+)`")


def package_roots() -> list[Path]:
    """Where a file name may start: this checkout, its package, and the folder above each
    installed sister package (so its own name comes first: `journey_walker/explore/x.py`)."""
    roots = [ROOT, ROOT / "src" / "journey"]
    for name in PACKAGES[1:]:
        spec = importlib.util.find_spec(name)
        if spec is not None and spec.submodule_search_locations:
            roots.append(Path(next(iter(spec.submodule_search_locations))).parent)
    return roots


def file_exists(name: str, roots: list[Path]) -> bool:
    """`name` is a file under one of `roots`, by its whole path from there."""
    return any((root / name).is_file() for root in roots)


def module_exists(dotted: str) -> bool:
    """`dotted` names a module, or a name inside one ("journey_core.llm.LLM")."""
    parts = dotted.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            found: object = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for attr in parts[cut:]:
            if not hasattr(found, attr):
                return False
            found = getattr(found, attr)
        return True
    return False


def test_files_and_modules_the_docs_name_exist() -> None:
    """A file or module named in backticks is where the page says: after a part moved to
    a package of its own, the page names it there (`journey_walker/explore/replay.py`)."""
    roots = package_roots()
    stale = []
    for page in CODE_PAGES:
        text = page.read_text(encoding="utf-8")
        stale += [f"{page.name}: {n}" for n in FILE_NAME.findall(text)
                  if n not in EXAMPLES and not file_exists(n, roots)]
        stale += [f"{page.name}: {n}" for n in MODULE_NAME.findall(text)
                  if page.name != "TELEMETRY.md" and not module_exists(n)]
    assert stale == []

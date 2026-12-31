"""The module boundaries that docs/ARCHITECTURE.md promises, checked from the imports.

These rules are what keeps the design honest as the code grows: only the composition root
picks real tools, the dashboard only reads, telemetry is handed facts, and each part uses
only what the map (`ALLOWED`) lists for it.

They are about the parts in this repository. Research, the explorer, the phone, the guard,
the journey list and the modules live in packages of their own, and the rules about their
insides (research never reads the app's source, the explorer never sees the measuring
stick) are checked there. A rule here that names a part with no file here would pass on
nothing, so `offenders` refuses one.
"""

import ast
import importlib.util
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "journey"
# Parts that grew into packages of their own keep their part names here, so one map of
# who may use whom still covers the whole program: `journey_core.screen` is the part
# "screen". Rules about a sister package's insides are checked in its own repository.
SISTERS = {"journey_core": "journey", "journey_walker": "journey", "a11y_lens": "journey",
           "journey_finder": "journey.research"}


def canonical(name: str) -> str:
    """`journey_core.book.Book` -> `journey.book.Book`; any other name is kept."""
    for sister, home in SISTERS.items():
        if name == sister or name.startswith(f"{sister}."):
            return home + name[len(sister):]
    return name


def root_of(package_name: str) -> Path:
    """Where an installed package's files are (journey's own: this checkout's src)."""
    if package_name == "journey":
        return SRC
    spec = importlib.util.find_spec(package_name)
    assert spec is not None, package_name
    assert spec.submodule_search_locations, package_name
    return Path(next(iter(spec.submodule_search_locations)))


def source_of(module: str) -> Path:
    """The file of one of journey's parts ("llm.claude_code"), wherever it now lives."""
    for sister, home in (("journey", "journey"), *SISTERS.items()):
        prefix = home.removeprefix("journey").lstrip(".")
        if prefix and not module.startswith(f"{prefix}."):
            continue
        rel = module.removeprefix(f"{prefix}.") if prefix else module
        path = root_of(sister).joinpath(*rel.split(".")).with_suffix(".py")
        if path.exists():
            return path
    raise FileNotFoundError(module)
HIDDEN: list[str] = []       # imports these rules could not read: relative, or by a computed name
IMPORTERS = ("import_module", "__import__")


def called(node: ast.Call) -> str:
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def imports() -> dict[str, set[str]]:
    """module ("explore.agent") -> everything it imports ("journey.book", "subprocess"),
    by an import statement or by name through importlib."""
    found: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        name = ".".join(path.relative_to(SRC).with_suffix("").parts)
        wanted: set[str] = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                wanted |= {canonical(alias.name) for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                if node.level or not node.module:
                    HIDDEN.append(f"{name}: a relative import")
                    continue
                module = canonical(node.module)
                wanted.add(module)
                wanted |= {f"{module}.{alias.name}" for alias in node.names}
            elif isinstance(node, ast.Call) and called(node) in IMPORTERS:
                first = node.args[0] if node.args else None
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    wanted.add(first.value)
                else:
                    HIDDEN.append(f"{name}: an import by a computed name")
        found[name] = wanted
    return found


IMPORTS = imports()


def test_every_import_is_written_out_so_these_rules_can_read_it() -> None:
    """A relative import (`from . import x`) or `import_module(name)` would walk straight
    past every rule below."""
    assert HIDDEN == []


def package(module: str) -> str:
    return module.split(".", maxsplit=1)[0]


def uses(module: str, *targets: str) -> set[str]:
    """Which of `targets` (journey sub-packages or modules) `module` imports."""
    return {t for t in targets
            if any(i == f"journey.{t}" or i.startswith(f"journey.{t}.") for i in IMPORTS[module])}


PARTS = {package(m) for m in IMPORTS}         # the parts that have a file in this repository


def offenders(modules_in: str, *targets: str) -> dict[str, set[str]]:
    """The files of the part `modules_in` that import one of `targets`, with what they
    import. The part must be one of this repository's: a rule about files that are not
    here looks at nothing, and could never fail."""
    assert modules_in in PARTS, f"no part {modules_in!r} here: this rule would pass on nothing"
    return {m: hit for m in IMPORTS if package(m) == modules_in and (hit := uses(m, *targets))}


def test_a_rule_about_a_part_that_is_not_here_is_refused() -> None:
    """The explorer, research and the guard moved to packages of their own: a rule that
    still named one here would look at no file."""
    for gone in ("explore", "research", "safety", "book", "device", "llm"):
        with pytest.raises(AssertionError, match="would pass on nothing"):
            offenders(gone, "pipeline")


def test_the_lower_layers_know_nothing_of_the_stages_above_them() -> None:
    stages = ("research", "explore", "live", "lessons", "pipeline", "cli")
    for layer in ("source", "coverage", "scorecard", "wcag21", "checkup", "score", "telemetry"):
        assert offenders(layer, *stages) == {}, layer


def public_names(module: str) -> set[str]:
    """The classes and functions a module defines at its top level."""
    tree = ast.parse(source_of(module).read_text(encoding="utf-8"))
    return {n.name for n in tree.body
            if isinstance(n, ast.ClassDef | ast.FunctionDef) and not n.name.startswith("_")}


def test_only_the_composition_root_picks_real_tools() -> None:
    """A real tool is reached by its module or by its name re-exported from the package."""
    adapters = {"device.android.adb": "device.android", "device.android.device": "device.android",
                "device.android.reader": "device.android", "device.android.settings":
                "device.android", "llm.claude_code": "llm", "llm.api": "llm"}
    may = {"pipeline", "doctor"}
    seen: set[str] = set()
    for adapter, home in adapters.items():
        reexported = [f"{home}.{name}" for name in public_names(adapter)]
        users = {m for m in IMPORTS
                 if uses(m, adapter, *reexported) and package(m) != package(home)}
        assert users <= may, (adapter, users - may)
        seen |= users
    assert "pipeline" in seen           # the rule is looking at names that are really used


STARTS_PROGRAMS = ("subprocess", "pty", "multiprocessing", "asyncio.subprocess")
OS_STARTERS = ("system", "popen", "startfile", "fork", "forkpty")
OS_STARTER_FAMILIES = ("exec", "spawn", "posix_spawn")


def starts_a_program(name: str) -> bool:
    return name in OS_STARTERS or name.startswith(OS_STARTER_FAMILIES)


def program_starters() -> set[str]:
    """The modules that can start another program: by subprocess and its kin, or by one of
    os's own ways (os.system, os.popen, os.exec*, os.spawn*)."""
    found = {m for m, wanted in IMPORTS.items()
             if any(w == s or w.startswith(f"{s}.") for w in wanted for s in STARTS_PROGRAMS)
             or any(w.startswith("os.") and starts_a_program(w[3:]) for w in wanted)}
    for path in SRC.rglob("*.py"):
        module = ".".join(path.relative_to(SRC).with_suffix("").parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == "os" and starts_a_program(node.attr)):
                found.add(module)
    return found


def test_journey_itself_starts_no_other_program() -> None:
    """Every program journey runs (adb, claude, git) is started by an adapter in a sister
    package, which checks its own rule; journey only composes them."""
    assert program_starters() == set()


def test_the_rule_about_starting_programs_knows_every_way() -> None:
    for name in ("system", "popen", "execv", "execvpe", "spawnl", "posix_spawnp", "fork"):
        assert starts_a_program(name), name
    for name in ("path", "environ", "replace", "getpid", "fspath"):
        assert not starts_a_program(name), name


def test_the_dashboard_only_reads() -> None:
    """It may use each stage's records and data types, never a stage's logic, a model or
    a phone."""
    readers = {"activity", "book", "catalog", "coverage", "errors", "imaging", "workspace",
               "live", "record", "lessons.lesson", "research.estimate",
               "source.Scope", "source.SourceMap", "source.SourcePath", "source.SourceScreen"}
    for module, wanted in IMPORTS.items():
        if package(module) != "live":
            continue
        inside = {i.removeprefix("journey.") for i in wanted if i.startswith("journey.")}
        # `from journey.source import SourceMap` names both the module and the type: the
        # type is what is judged
        inside = {i for i in inside if not any(o.startswith(f"{i}.") for o in inside)}
        strangers = {i for i in inside
                     if not any(i == r or i.startswith(f"{r}.") for r in readers)}
        assert strangers == set(), (module, strangers)


def test_the_dashboard_takes_only_the_journey_lists_read_functions() -> None:
    """The journey list has writers (BookStore, write_json) next to its readers. The
    dashboard may name the readers only, so it cannot change a list even by mistake."""
    readers = {"journey.book.read_book", "journey.book.read_events"}
    for module, wanted in IMPORTS.items():
        if package(module) != "live":
            continue
        from_book = {i for i in wanted if i.startswith("journey.book.")}
        assert from_book <= readers, (module, from_book - readers)
        assert "journey.book" not in wanted or from_book, f"{module} imports all of journey.book"


def test_the_dashboard_reads_a_commands_record_and_never_writes_one() -> None:
    """journey.activity holds the writer (Activity, running) next to the reader. The
    dashboard may name the reader and the words of the record, nothing that writes."""
    reading = {"read", "live", "RUNNING", "DONE", "NOW", "TODO", "PAUSED", "FAILED", "STOPPED"}
    for module, wanted in IMPORTS.items():
        if package(module) != "live":
            continue
        named = {i.removeprefix("journey.activity.") for i in wanted
                 if i.startswith("journey.activity.")}
        assert named <= reading, (module, named - reading)
        assert "journey.activity" not in wanted or named, f"{module} imports all of it"


def test_nothing_reaches_back_into_the_pipeline_or_the_command_line() -> None:
    for module in IMPORTS:
        if module not in ("cli", "__main__", "pipeline"):
            assert uses(module, "pipeline", "cli") == set(), module


# Every part in this repository and what it may import from the rest of the program. A
# part can be lifted into a repository of its own together with what it lists here (and
# what those list), and nothing else; docs/architecture-parts.md, "Parts and how to split them",
# says which parts are meant to stand alone. A new import between parts must be added here
# on purpose.
KERNEL = {"errors", "catalog", "workspace", "book"}      # the journey list and where it lives
# The modules: each one capability, in a package of its own, following a11y_lens.module.
MODULES = {"screenreader", "colors", "layout", "words", "keys", "motion", "localization"}
CHECKS = MODULES | {"scorecard", "wcag21"}
STAGES_AND_BELOW = KERNEL | CHECKS | {
    "checkup",
    "activity", "builder", "config", "coverage", "device", "explore", "imaging", "lessons",
    "builds", "live", "llm",
    "module", "modules", "platform", "report", "research", "safety", "score",
    "telemetry",
    "record", "screen", "source", "stopping"}
ALLOWED: dict[str, set[str]] = {
    # what a part may use, by part name; the parts used that live in a sister package keep
    # their name ("book" is journey_core.book, "explore" is journey_walker.explore)
    "catalog": {"errors"},
    # the settings; how JOURNEY_BACKEND is read is journey_core.llm's rule, for every tool
    "config": {"errors", "llm"},
    # what a running command says it is doing: a small file next to the journey list
    "activity": {"book", "errors", "workspace"},
    "source": {"catalog", "errors"},          # a bridge to mobile-screen-graph
    # "files": apps.toml is written whole (journey_core.files)
    "builds": {"catalog", "errors", "files", "workspace"},   # a bridge to mobile-app-depot
    "coverage": {"screen", "source"},       # the screen types and the source map's types
    "lessons": {"book", "errors", "llm"},
    "score": {"book", "errors"},
    # what journey records of its own use: it is handed plain facts by the program and
    # never reads a book, a step log or a lesson signal itself
    "telemetry": {"workspace"},
    "scorecard": set(),
    "wcag21": set(),
    "checkup": set(),              # what a check will do and cost, from the plain list
    # the builder feeds picked modules their walks; it is handed them, and knows none
    "builder": KERNEL | {"explore", "imaging", "module", "platform", "record", "scorecard",
                         "screen", "wcag21"},
    # the views and the program around them
    "live": KERNEL | {"activity", "coverage", "explore", "imaging", "lessons", "record",
             "research", "source"},
    "report": {"book", "live"},
    "doctor": {"config", "device", "errors", "llm"},
    # "walk": the walker's own reset (journey_walker.walk), so it is written once
    "pipeline": STAGES_AND_BELOW | {"journey", "walk"},
    "cli": STAGES_AND_BELOW | {"doctor", "journey", "pipeline"},
    "__main__": {"cli"},
    "__init__": set(),                     # the package itself: its version and nothing else
}


def test_the_map_has_a_row_for_every_part_here_and_for_no_other() -> None:
    """A row for a part with no file in this repository is a rule about nothing."""
    assert set(ALLOWED) == PARTS, set(ALLOWED) ^ PARTS


def parts_used(module: str) -> set[str]:
    """The parts of journey (top-level packages or modules) that `module` imports."""
    used = set()
    for name in IMPORTS[module]:
        if name == "journey" or name.startswith("journey."):
            rest = name.split(".")
            used.add(rest[1] if len(rest) > 1 and rest[1] != "__version__" else "journey")
    return used - {package(module)}


def test_every_part_imports_only_what_it_is_allowed() -> None:
    for module in IMPORTS:
        part = package(module)
        assert part in ALLOWED, f"{part} is a new part: add it to ALLOWED"
        extra = parts_used(module) - ALLOWED[part]
        assert not extra, f"{module} imports {sorted(extra)}, which {part} may not use"


def test_no_two_parts_depend_on_each_other() -> None:
    """The parts form layers: following the allowed imports never comes back round."""
    def reach(part: str, seen: frozenset[str]) -> None:
        for other in ALLOWED.get(part, set()):
            assert other not in seen, f"import loop: {' -> '.join([*seen, other])}"
            reach(other, seen | {other})

    for part in ALLOWED:
        reach(part, frozenset({part}))


def test_telemetry_is_handed_facts_and_reads_no_record_itself() -> None:
    """What journey records of its own use is built from plain numbers the program hands
    it: it never opens a journey list, a step log, a lesson or a score, never a model or a
    phone, so nothing it was not given can slip into an event."""
    used = set().union(*(parts_used(m) for m in IMPORTS if package(m) == "telemetry"))
    assert used <= {"workspace"}, used
    assert offenders("telemetry", "book", "lessons", "score", "explore", "llm", "device",
                     "source", "research", "live") == {}


def test_the_builder_and_the_dashboard_know_no_module() -> None:
    """The builder is handed picks and the dashboard a list: neither imports a module or
    the list of them, so a new module needs no change in either."""
    assert offenders("builder", *MODULES, "modules") == {}
    assert offenders("live", *MODULES, "modules", "module", "builder") == {}


INPUT_METHODS = ("tap", "long_press", "swipe", "type_text", "clear_text", "press_back",
                 "press_enter", "hide_keyboard")


def test_nothing_in_journey_touches_the_phone() -> None:
    """docs/SAFETY.md: Explorer -> Executor -> Guard -> Device. The executor lives in
    mobile-journey-walker, which checks that it alone calls the device's input; journey
    itself never calls an input method."""
    callers = set()
    for path in SRC.rglob("*.py"):
        module = ".".join(path.relative_to(SRC).with_suffix("").parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in INPUT_METHODS):
                callers.add(module)
    assert callers == set()


def is_private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def ours(module: str) -> bool:
    """`module` is journey's or a sister package's."""
    return module.split(".", maxsplit=1)[0] in {"journey", *SISTERS}


def journey_modules_named_in(tree: ast.Module) -> set[str]:
    """The local names a file gives to journey's own modules (`from journey import builder`,
    `import journey.screen as screen`)."""
    named = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and ours(node.module or ""):
            top, *rest = (node.module or "").split(".")
            base = root_of(top).joinpath(*rest)
            named |= {alias.asname or alias.name for alias in node.names
                      if (base / alias.name).is_dir() or (base / f"{alias.name}.py").exists()}
        elif isinstance(node, ast.Import):
            named |= {alias.asname for alias in node.names
                      if ours(alias.name) and alias.asname}
    return named


def test_no_file_reaches_into_another_files_private_names() -> None:
    """A name that starts with an underscore belongs to the file that defines it. Taking it
    from another file (`from journey.x import _helper`, or `x._helper`) ties the two
    together where nothing says so: what is shared is made public, or moved."""
    reached = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        modules = journey_modules_named_in(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and ours(node.module or ""):
                reached += [f"{path.name}: {node.module}.{a.name}" for a in node.names
                            if is_private(a.name)]
            elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in modules and is_private(node.attr)):
                reached.append(f"{path.name}: {node.value.id}.{node.attr}")
    assert reached == []


def test_the_rule_about_private_names_sees_a_module_by_its_local_name() -> None:
    tree = ast.parse("from journey import builder\nimport journey_core.screen as screen\n"
                     "from journey_core.screen import Element\n"
                     "from a11y_lens.colors import pixels\n")
    assert journey_modules_named_in(tree) == {"builder", "screen", "pixels"}


def test_only_the_source_bridge_uses_the_screen_counting_package() -> None:
    """mobile-screen-graph is reached through journey.source alone, so the rules above
    about who may see the source map also cover the package behind it."""
    users = {module for module, names in IMPORTS.items()
             if any(n == "mobile_screen_graph" or n.startswith("mobile_screen_graph.")
                    for n in names)}
    assert users == {"source"}, users


def test_only_the_builds_bridge_uses_the_app_depot_package() -> None:
    """mobile-app-depot (store downloads, installs) is reached through journey.builds
    alone."""
    users = {module for module, names in IMPORTS.items()
             if any(n == "mobile_app_depot" or n.startswith("mobile_app_depot.")
                    for n in names)}
    assert users == {"builds"}, users

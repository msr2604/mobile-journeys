"""The dashboard page: bundling its parts, and running the front-end's own tests."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from journey.live.page import MODULES, build_page, bundle_script, script_safe

WEB = Path(__file__).resolve().parents[1] / "src" / "journey" / "live" / "web"
NODE = shutil.which("node")


def test_the_page_is_one_self_contained_file() -> None:
    page = build_page()
    assert "/*__CSS__*/" not in page
    assert "/*__JS__*/" not in page
    assert "const EMBEDDED = /*__STATE__*/null;" in page         # live mode: no state inside
    assert not re.search(r"<script[^>]+src=|<link[^>]+href=", page)   # nothing fetched from outside
    assert page.count("<script>") == 1


def test_the_coverage_sheet_scrolls_by_keys_and_nothing_is_faded_or_hard_to_see() -> None:
    page = build_page()
    assert re.search(r'<div class="sheet" id="covsheet" tabindex="0" aria-label="[^"]+">', page)
    assert '[tabindex=\\"0\\"]' in page                 # the focus trap knows the sheet
    assert 'box.querySelector(".sheet")' in page        # and opening the sheet focuses it
    assert not re.search(r"main\.old[^{]*\{[^}]*opacity", page)   # an old picture is not faded
    assert ".overlay :focus-visible { outline-color: #fff; }" in page


def test_the_bundle_has_no_module_syntax_left() -> None:
    script = bundle_script()
    assert not re.search(r"^(import|export) ", script, re.M)
    for name in ("function esc(", "function journeyRow(", "async function poll("):
        assert name in script


def test_every_import_is_one_line_so_the_bundler_can_drop_it() -> None:
    for name in MODULES:
        text = (WEB / name).read_text()
        for line in text.splitlines():
            if line.startswith("import "):
                assert line.rstrip().endswith(";"), f"{name}: {line}"
                assert " from \"./" in line, f"{name} imports from outside the page: {line}"


def test_no_two_modules_define_the_same_name() -> None:
    """The bundle is one script, so a name defined twice would be an error in the browser."""
    seen: dict[str, str] = {}
    declared = re.compile(
        r"^(?:export )?(?:async )?(?:function|const|let) ([A-Za-z_$][\w$]*)", re.M)
    for name in MODULES:
        for found in declared.findall((WEB / name).read_text()):
            assert found not in seen, f"{found} is defined in {seen.get(found)} and {name}"
            seen[found] = name


def test_a_report_carries_its_state_and_cannot_be_broken_by_it() -> None:
    page = build_page({"app": {"name": "</script><script>alert(1)</script>"}})
    assert "/*__STATE__*/null" not in page
    assert "</script><script>alert(1)" not in page
    assert page.count("</script>") == 1


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_bundled_script_parses(tmp_path: Path) -> None:
    script = tmp_path / "bundle.js"
    script.write_text('"use strict";\nconst EMBEDDED = null;\n' + bundle_script())
    done = subprocess.run([str(NODE), "--check", str(script)], capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_front_end_tests_pass() -> None:
    """The page's own tests (tests/web, node's built-in runner) are part of `make check`."""
    tests = sorted(str(p) for p in (Path(__file__).parent / "web").glob("*.test.mjs"))
    assert tests
    done = subprocess.run([str(NODE), "--test", *tests], capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]


def test_no_text_in_the_state_can_end_or_comment_out_the_script() -> None:
    hostile = {"name": "<!-- <script> </SCRIPT > \u2028 \u2029 <b>"}
    payload = script_safe(json.dumps(hostile, ensure_ascii=False))
    assert "<" not in payload
    assert "\u2028" not in payload
    assert "\u2029" not in payload
    assert json.loads(payload) == hostile                # and it still reads back the same

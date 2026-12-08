"""The colours part: measured contrast, colour-vision views, and the model's review."""

import io
from typing import Any

import pytest
from a11y_lens.colors import KINDS, luminance, measure, measure_parts, ratio, review, simulate
from a11y_lens.colors.contrast import beneath, ink_share, on_top, shown
from a11y_lens.colors.module import COLOURS, findings_of
from a11y_lens.colors.vision import MATRICES
from a11y_lens.module import Step, Tools, Walked
from journey_core.imaging import brightness, theme_of
from journey_core.llm import Request
from journey_core.screen import Element, Observation
from journey_core.testing import FakeLLM, el


def test_the_contrast_ratio_is_wcags() -> None:
    assert ratio((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0)
    assert ratio((255, 255, 255), (0, 0, 0)) == pytest.approx(21.0)      # order does not matter
    assert ratio((90, 90, 90), (90, 90, 90)) == pytest.approx(1.0)
    assert ratio((119, 119, 119), (255, 255, 255)) == pytest.approx(4.48, abs=0.01)   # #777: fails
    assert ratio((118, 118, 118), (255, 255, 255)) >= 4.5                # #767676: just passes
    assert luminance((255, 255, 255)) == pytest.approx(1.0)


def test_every_colour_vision_matrix_keeps_white_white() -> None:
    for kind, matrix in MATRICES.items():
        rows = [matrix[i:i + 3] for i in (0, 4, 8)]
        assert all(sum(row) == pytest.approx(1.0, abs=1e-4) for row in rows), kind


def picture(background: tuple[int, int, int], boxes: list[tuple[tuple[int, int, int, int],
                                                               tuple[int, int, int]]]) -> bytes:
    """A flat screen with "text": each box gets stripes of ink, like lines of letters."""
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.new("RGB", (400, 800), background)
    pen = draw.Draw(img)
    for (x1, y1, x2, y2), ink in boxes:
        for y in range(y1 + 6, y2 - 6, 8):
            pen.rectangle((x1 + 6, y, x2 - 6, y + 3), fill=ink)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def test_text_contrast_is_measured_from_the_pixels() -> None:
    png = picture((255, 255, 255), [((20, 100, 380, 140), (0, 0, 0)),
                                    ((20, 200, 380, 240), (170, 170, 170))])
    found = measure(png, [el(0, "Clear text", clickable=False, bounds=(20, 100, 380, 140)),
                          el(1, "Faint hint", clickable=False, bounds=(20, 200, 380, 240)),
                          el(2, "", clickable=False, bounds=(20, 300, 380, 340))],
                    points_per_pixel=1.0)
    by_text = {m.text: m for m in found}
    assert found[0].text == "Faint hint"                    # lowest first
    assert not by_text["Faint hint"].passes
    assert by_text["Faint hint"].ratio < 3
    assert by_text["Clear text"].passes
    assert by_text["Clear text"].ratio > 15
    assert len(found) == 2                                  # the element without text is skipped


def test_text_is_large_by_the_height_of_its_letters_not_of_its_box() -> None:
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.new("RGB", (400, 800), (255, 255, 255))
    pen = draw.Draw(img)
    grey = (130, 130, 130)
    pen.rectangle((40, 110, 300, 135), fill=grey)        # ink 26 points tall: a large font
    pen.rectangle((40, 320, 300, 330), fill=grey)        # ink 11 points tall in a 60-point box
    for y in range(510, 690, 20):                        # a paragraph: many lines of small text
        pen.rectangle((40, y, 360, y + 10), fill=grey)
    out = io.BytesIO()
    img.save(out, format="PNG")
    found = measure(out.getvalue(), [
        el(0, "Title", clickable=False, bounds=(20, 100, 380, 150)),
        el(1, "Button", bounds=(20, 300, 380, 360)),
        el(2, "A long paragraph that runs over several lines of text here",
           clickable=False, bounds=(20, 500, 380, 700))], points_per_pixel=1.0)
    needed = {m.text[:5]: m.needed for m in found}
    assert needed == {"Title": 3.0, "Butto": 4.5, "A lon": 4.5}


def test_how_large_a_font_is_does_not_depend_on_which_letters_were_written() -> None:
    """The same font leaves less ink for "SETTINGS" (nothing hangs below the line) and for
    "see more now" (nothing rises above the small letters) than for "Typography"."""
    assert ink_share("Typography") == pytest.approx(0.93)
    assert ink_share("SETTINGS") == pytest.approx(0.72)
    assert ink_share("see more now") == pytest.approx(0.53)
    assert ink_share("設定") == pytest.approx(0.93)            # another script: its full height
    # a 20-point font, by the ink each of them leaves
    for text, ink in (("Typography", 18.6), ("SETTINGS", 14.4), ("see more now", 10.6)):
        assert ink / ink_share(text) == pytest.approx(20, abs=0.1)


def test_a_ratio_is_compared_as_measured_and_never_written_as_more_than_it_is() -> None:
    pytest.importorskip("PIL.Image")
    almost = ratio((0, 0, 0), (89, 89, 89))                  # 2.998 to 1
    assert almost < 3.0
    assert shown(almost) == 2.99                             # not "3.0 to 1, needs 3.0"
    png = picture((89, 89, 89), [((20, 100, 380, 140), (0, 0, 0))])
    found = measure(png, [el(0, "Nearly", clickable=False, bounds=(20, 100, 380, 140))],
                    points_per_pixel=1.0)                    # large text: it needs 3.0
    assert [(m.ratio, m.needed, m.passes) for m in found] == [(2.99, 3.0, False)]


def test_text_with_something_drawn_over_it_is_not_measured_as_its_own() -> None:
    """A sheet opened over a page: the page's text shows the sheet's pixels, not its own."""
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((20, 100, 380, 140), (150, 150, 150))])   # 2.9 to 1
    under = el(0, "Page text", clickable=False, bounds=(20, 100, 380, 140))
    sheet = el(1, "", clickable=False, bounds=(0, 60, 400, 800))
    alone = measure(png, [under], points_per_pixel=1.0)
    assert [(m.hidden, m.passes) for m in alone] == [(False, False)]
    beneath = measure(png, [under, sheet], points_per_pixel=1.0)
    assert [(m.hidden, m.passes) for m in beneath] == [(True, True)]   # handed on, not failed


def test_red_and_green_merge_for_green_weak_vision_and_grey_has_no_colour() -> None:
    image = pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((0, 0, 200, 400), (220, 40, 40)),
                                    ((200, 0, 400, 400), (40, 160, 40))])

    def colours(data: bytes) -> tuple[tuple[int, ...], tuple[int, ...]]:
        img = image.open(io.BytesIO(data)).convert("RGB")
        return img.getpixel((100, 8)), img.getpixel((300, 8))      # inside each ink stripe

    def apart(a: tuple[int, ...], b: tuple[int, ...]) -> int:
        return sum(abs(x - y) for x, y in zip(a, b, strict=True))

    seen = simulate(png, "deutan", max_side=0)
    assert seen is not None
    assert apart(*colours(seen)) < apart(*colours(png)) / 2        # much harder to tell apart
    grey = simulate(png, "no colour", max_side=0)
    assert grey is not None
    assert len(set(colours(grey)[0])) == 1
    assert simulate(png, "x-ray") is None
    assert simulate(b"not a picture", "protan") is None            # never raises


def reviewer(findings: list[dict[str, Any]], seen: list[Request]) -> FakeLLM:
    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        return {"findings": findings, "summary": "one line"}

    return FakeLLM(answer, cost_usd=0.03)


def test_the_model_sees_the_screen_next_to_every_colour_vision_view() -> None:
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((20, 200, 380, 222), (170, 170, 170))])
    seen: list[Request] = []
    result = review(reviewer([], seen), png,
                    [el(0, "Faint hint", clickable=False, bounds=(20, 200, 380, 222))])
    assert len(seen[0].images) == 1 + len(KINDS)
    assert result.views == KINDS
    assert '"Faint hint"' in seen[0].prompt                 # the measured failure is passed on
    assert result.verdict == "fails"                        # a measured failure fails the screen
    assert [m.text for m in result.failed] == ["Faint hint"]
    assert result.cost_usd == 0.03
    assert result.to_dict()["contrast_failures"][0]["needed"] == 4.5


def test_the_verdict_is_set_by_code_from_what_was_measured_and_seen() -> None:
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((20, 100, 380, 140), (0, 0, 0))])
    text = [el(0, "Clear text", clickable=False, bounds=(20, 100, 380, 140))]
    serious = {"kind": "colour_only", "where": "status dot", "what": "red or green only",
               "who": ["protan", "deutan"], "severity": "serious"}
    minor = {**serious, "severity": "minor"}
    junk = [{"kind": "made_up", "where": "x", "what": "y", "who": [], "severity": "serious"},
            {"kind": "colour_only", "where": "x", "what": "", "who": [], "severity": "serious"},
            "not a finding"]
    assert review(reviewer([], []), png, text).verdict == "passes"
    assert review(reviewer([minor], []), png, text).verdict == "check"
    assert review(reviewer([serious], []), png, text).verdict == "fails"
    cleaned = review(reviewer(junk, []), png, text)
    assert (cleaned.verdict, cleaned.seen) == ("passes", [])      # unusable findings are dropped


def test_the_model_says_whether_a_faint_thing_is_text_or_a_part() -> None:
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [])
    said = [{"kind": kind, "where": "top bar", "what": "hard to see", "who": ["low vision"],
             "severity": "minor"}
            for kind in ("low_contrast_text", "low_contrast_part", "vanishes", "low_contrast")]
    seen: list[Request] = []
    result = review(reviewer(said, seen), png)
    kinds = seen[0].schema["properties"]["findings"]["items"]["properties"]["kind"]["enum"]
    assert {"low_contrast_text", "low_contrast_part"} <= set(kinds)
    assert "low_contrast" not in kinds                      # text or part: the model must say
    assert [f.kind for f in findings_of(result, "Home")] == [
        "low_contrast_text", "low_contrast_part", "vanishes"]
    # each kind it can say has a rule, but what vanishes for people who see colour
    # differently is hard to see, not meaning told by colour alone (1.4.1): no rule asks it
    assert set(COLOURS.rules) >= set(kinds) - {"other", "vanishes"}
    assert "vanishes" not in COLOURS.rules
    assert "only its colour set it apart" in seen[0].system  # vanishing: colour alone
    assert result.version == "colours-4"


def test_a_bare_screenshot_is_reviewed_and_says_what_was_not_measured() -> None:
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [])
    result = review(reviewer([], []), png)
    assert result.measured == []
    assert "not measured" in result.notes[0]


def test_thin_light_text_is_measured_by_its_strongest_pixels() -> None:
    """Letters are drawn in many soft shades: no one shade covers much, together they do."""
    image = pytest.importorskip("PIL.Image")
    img = image.new("RGB", (400, 200), (32, 32, 32))
    px = img.load()
    for x in range(40, 360, 4):                          # thin strokes, each a different shade
        for y in range(80, 120):
            shade = 150 + (x * 7 + y * 3) % 90
            px[x, y] = (shade, shade, shade)
    out = io.BytesIO()
    img.save(out, format="PNG")
    found = measure(out.getvalue(), [el(0, "Thin text", clickable=False,
                                        bounds=(0, 0, 400, 200))], points_per_pixel=1.0)
    assert len(found) == 1
    assert found[0].ratio > 4.5                          # light grey on near black: readable


def test_text_with_almost_no_contrast_is_handed_on_not_failed() -> None:
    """Code cannot tell covered text from text too faint to see, so it does not decide."""
    pytest.importorskip("PIL.Image")
    png = picture((32, 32, 32), [((20, 100, 380, 140), (40, 40, 48))])     # 1.1 to 1: a panel
    covered = [el(0, "Language", clickable=False, bounds=(20, 100, 380, 140))]
    found = measure(png, covered, points_per_pixel=1.0)
    assert [(m.hidden, m.passes) for m in found] == [(True, True)]
    seen: list[Request] = []
    result = review(reviewer([], seen), png, covered)
    assert result.failed == []
    assert result.verdict == "passes"
    assert "shows almost no contrast" in seen[0].prompt        # the model is asked to look
    assert result.to_dict()["not_seen"] == ["Language"]


def test_the_ratio_is_worked_out_from_true_colours_not_rounded_ones() -> None:
    """White on #008800 is 4.64 to 1 and passes; rounding the colours first made it fail."""
    pytest.importorskip("PIL.Image")
    png = picture((0, 136, 0), [((20, 100, 380, 130), (255, 255, 255))])
    found = measure(png, [el(0, "Go", clickable=False, bounds=(20, 100, 380, 130))],
                    points_per_pixel=1.0)
    assert found[0].ratio == pytest.approx(ratio((255, 255, 255), (0, 136, 0)), abs=0.01)
    assert found[0].passes


def test_a_switched_off_control_is_not_measured() -> None:
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((20, 100, 380, 130), (190, 190, 190))])
    off = [el(0, "Save", bounds=(20, 100, 380, 130), enabled=False)]
    assert measure(png, off, points_per_pixel=1.0) == []


def test_a_bar_or_a_picture_is_not_measured_as_text() -> None:
    """A progress bar's "text" is its value ("33.0") and a picture's is its description:
    what is drawn there is a bar or a picture, not letters."""
    pytest.importorskip("PIL.Image")
    png = picture((255, 255, 255), [((20, 100, 380, 130), (190, 190, 190)),
                                    ((20, 200, 380, 230), (190, 190, 190))])
    bar = el(0, "33.0", cls="android.widget.ProgressBar", clickable=False,
             bounds=(20, 100, 380, 130))
    photo = el(1, "Milton in 2024", cls="android.widget.ImageView", clickable=False,
               bounds=(20, 200, 380, 230))
    assert measure(png, [bar, photo], points_per_pixel=1.0) == []


def test_a_part_with_no_name_is_called_so_not_by_its_class() -> None:
    pytest.importorskip("PIL.Image")
    png = drawn([("plus", (20, 20, 80, 80), (200, 200, 200))])
    nameless = Element(index=0, cls="android.widget.LinearLayout", clickable=True,
                       bounds=(20, 20, 80, 80))
    assert [p.name for p in measure_parts(png, [nameless])] == ["no name (LinearLayout)"]


def test_the_summary_says_how_many_texts_had_their_contrast_measured() -> None:
    """Text over a picture, or with almost no contrast in its box, is left to the model's
    eye: the summary says how much of the text was measured, so a clean result is read for
    what it covers."""
    png = picture((255, 255, 255), [((20, 100, 380, 140), (0, 0, 0)),
                                    ((20, 300, 380, 340), (225, 225, 225))])
    walked = Walked("a", "A", ended="completed", steps=(Step(
        name="Home", screen=Observation(png=png, elements=(
            el(0, "Clear text", clickable=False, bounds=(20, 100, 380, 140)),
            el(1, "Faded out", clickable=False, bounds=(20, 300, 380, 340))),
            foreground="com.example", size=(400, 800), units_per_pixel=1.0),
        picture=lambda: png),))
    assert COLOURS.judge is not None
    result = COLOURS.judge(Tools(reviewer([], [])), walked)
    assert "contrast was measured on 1 of 2 texts" in result.summary
    assert (result.facts["texts"], result.facts["texts_measured"]) == (2, 1)


def test_a_review_is_used_again_only_for_a_screen_with_the_same_words() -> None:
    """Two articles have one structure. A review of one must not be filed under the
    other's name: a finding would name one screen and describe another."""
    png = picture((255, 255, 255), [((20, 100, 380, 140), (0, 0, 0))])

    def article(title: str) -> Walked:
        shown = Observation(png=png, elements=(
            el(0, title, clickable=False, resource_id="com.example:id/title",
               bounds=(20, 100, 380, 140)),
            el(1, "Save", resource_id="com.example:id/save", bounds=(20, 600, 380, 700))),
            foreground="com.example", size=(400, 800), units_per_pixel=1.0)
        return Walked("a", title, ended="completed",
                      steps=(Step(name=f"{title} article", screen=shown, picture=lambda: png),))

    seen: list[Request] = []
    tools = Tools(reviewer([], seen))
    assert COLOURS.judge is not None
    for title in ("Moon", "Eiffel Tower", "Moon"):
        COLOURS.judge(tools, article(title))
    assert len(seen) == 2                                   # the second Moon is the first


def test_a_short_word_in_a_row_as_wide_as_the_screen_is_measured_by_its_letters() -> None:
    """A two-letter label in a full-width row covers so little of it that the strongest
    share of the row's pixels used to be the letters' soft edges: dark text on white came
    out as low contrast."""
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    font = pytest.importorskip("PIL.ImageFont")

    def row(text: str, size: int, ink: str) -> bytes:
        img = image.new("RGB", (1080, 400), "white")
        draw.Draw(img).text((48, 150), text, fill=ink, font=font.load_default(size=size))
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()

    for text, size, ink in (("No", 42, "#212121"), ("On", 42, "#212121"), ("OK", 37, "#000000"),
                            ("Settings and privacy", 42, "#212121")):
        found = measure(row(text, size, ink), [el(0, text, clickable=False,
                                                  bounds=(0, 137, 1080, 263))])[0]
        assert found.passes, (text, found.ratio)
        assert not found.hidden, text
        assert found.ratio > 12, (text, found.ratio)          # near black on white
    faint = measure(row("No", 42, "#aaaaaa"), [el(0, "No", clickable=False,
                                                  bounds=(0, 137, 1080, 263))])[0]
    assert not faint.passes                                  # and a faint one still fails
    assert 1.8 < faint.ratio < 3


def test_a_screen_is_light_or_dark_by_most_of_its_pixels() -> None:
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")

    def screenshot(grey: int, with_text: bool = False) -> bytes:
        picture = image.new("RGB", (60, 120), (grey, grey, grey))
        if with_text:                                        # a block of the opposite tone
            draw.Draw(picture).rectangle((5, 5, 55, 30), fill=(255 - grey,) * 3)
        out = io.BytesIO()
        picture.save(out, format="PNG")
        return out.getvalue()

    assert theme_of(screenshot(250)) == "light"
    assert theme_of(screenshot(18)) == "dark"
    assert theme_of(screenshot(120)) == ""                   # neither plainly: not guessed
    assert theme_of(b"not a picture") == ""
    assert theme_of(screenshot(10, with_text=True)) == "dark"    # the background decides
    value = brightness(screenshot(255))
    assert value is not None
    assert value > 0.99


# ---- the parts of a screen that are not text --------------------------------------------------
def drawn(shapes: list[tuple[str, tuple[int, int, int, int], tuple[int, int, int]]],
          background: tuple[int, int, int] = (255, 255, 255)) -> bytes:
    """A flat screen with shapes: "plus" draws an icon (a cross of lines), "box" a filled
    rectangle, "outline" a 3-pixel border, "underline" a 3-pixel line along the bottom,
    "inset" the same line 12 pixels above the bottom and 6 in from the sides, as a classic
    Android field draws it, "hint" a small line of pale text near the top."""
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.new("RGB", (400, 800), background)
    pen = draw.Draw(img)
    for shape, (x1, y1, x2, y2), colour in shapes:
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        if shape == "plus":
            pen.rectangle((cx - 12, cy - 2, cx + 12, cy + 2), fill=colour)
            pen.rectangle((cx - 2, cy - 12, cx + 2, cy + 12), fill=colour)
        elif shape == "box":
            pen.rectangle((x1, y1, x2 - 1, y2 - 1), fill=colour)
        elif shape == "outline":
            pen.rectangle((x1, y1, x2 - 1, y2 - 1), outline=colour, width=3)
        elif shape == "underline":
            pen.rectangle((x1, y2 - 3, x2 - 1, y2 - 1), fill=colour)
        elif shape == "inset":
            pen.rectangle((x1 + 6, y2 - 15, x2 - 7, y2 - 13), fill=colour)
        elif shape == "hint":
            for y in (y1 + 10, y1 + 16):
                pen.rectangle((x1 + 10, y, x1 + 160, y + 2), fill=colour)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def icon(index: int, name: str, bounds: tuple[int, int, int, int], **more: Any) -> Element:
    return Element(index=index, cls="android.widget.ImageButton", desc=name, clickable=True,
                   bounds=bounds, **more)


def field(index: int, hint: str, bounds: tuple[int, int, int, int]) -> Element:
    return Element(index=index, cls="android.widget.EditText", text=hint, clickable=True,
                   editable=True, bounds=bounds)


def test_an_icon_is_measured_against_its_own_background() -> None:
    pytest.importorskip("PIL.Image")
    png = drawn([("plus", (20, 20, 80, 80), (40, 40, 40)),          # dark on white: clear
                 ("plus", (100, 20, 160, 80), (200, 200, 200))])    # pale grey on white
    found = {p.name: p for p in measure_parts(png, [icon(0, "Add", (20, 20, 80, 80)),
                                                    icon(1, "Share", (100, 20, 160, 80))])}
    assert found["Add"].passes
    assert found["Add"].kind == "icon"
    assert not found["Share"].passes
    assert found["Share"].ratio == pytest.approx(ratio((200, 200, 200), (255, 255, 255)), 0.01)
    assert (found["Share"].colour, found["Share"].background) == ("#c8c8c8", "#ffffff")
    assert found["Share"].needed == 3.0


def test_what_is_not_an_icon_is_left_alone() -> None:
    pytest.importorskip("PIL.Image")
    png = drawn([("plus", (20, 20, 80, 80), (220, 220, 220))] * 1)
    words = el(0, "Save", bounds=(20, 20, 80, 80))                   # a button with words
    switch = Element(index=1, cls="android.widget.Switch", clickable=True, checkable=True,
                     bounds=(20, 20, 80, 80))                        # its state: the model's
    off = icon(2, "Share", (20, 20, 80, 80), enabled=False)          # switched off
    empty = icon(3, "Nothing", (200, 200, 260, 260))                 # nothing drawn
    row = icon(4, "Row", (0, 300, 400, 500))                         # too big to be an icon
    assert measure_parts(png, [words, switch, off, empty, row]) == []
    assert measure_parts(png, []) == []
    assert measure_parts(b"", [icon(0, "Add", (20, 20, 80, 80))]) == []


def test_a_part_with_something_drawn_over_it_is_not_measured() -> None:
    pytest.importorskip("PIL.Image")
    png = drawn([("plus", (20, 20, 80, 80), (220, 220, 220))])
    share = icon(0, "Share", (20, 20, 80, 80))
    glyph = Element(index=1, cls="android.widget.ImageView", bounds=(30, 30, 70, 70))
    panel = Element(index=2, cls="android.widget.FrameLayout", bounds=(0, 0, 300, 800))
    assert [p.name for p in measure_parts(png, [share, glyph])] == ["Share"]   # its own part
    assert measure_parts(png, [share, glyph, panel]) == []           # a panel lies on top
    assert [p.name for p in measure_parts(png, [panel, share])] == ["Share"]   # under it


def test_a_text_field_shows_where_to_type_by_its_fill_border_or_underline() -> None:
    pytest.importorskip("PIL.Image")
    boxes = {"filled": (20, 100, 380, 160), "outlined": (20, 200, 380, 260),
             "underlined": (20, 300, 380, 360), "faint": (20, 400, 380, 460),
             "bare": (20, 500, 380, 560)}
    png = drawn([("box", boxes["filled"], (230, 230, 240)),
                 ("underline", boxes["filled"], (60, 60, 60)),
                 ("outline", boxes["outlined"], (110, 110, 110)),
                 ("underline", boxes["underlined"], (40, 40, 200)),
                 ("outline", boxes["faint"], (225, 225, 225))])
    found = {p.name: p for p in measure_parts(
        png, [field(i, name, bounds) for i, (name, bounds) in enumerate(boxes.items())])}
    assert all(p.kind == "field" for p in found.values())
    assert [found[name].passes for name in ("filled", "outlined", "underlined")] == [True] * 3
    assert not found["faint"].passes                                 # a border too pale to see
    # no edge at all (a bare field inside a search bar's pill): nothing to measure, and the
    # rule does not ask a field to have an edge, so it is not "1.0 to 1"
    assert "bare" not in found


def test_a_weak_icon_fails_the_screen_and_a_field_with_a_faint_edge_asks_for_a_look() -> None:
    pytest.importorskip("PIL.Image")
    weak_icon = drawn([("plus", (20, 20, 80, 80), (200, 200, 200))])
    seen: list[Request] = []
    result = review(reviewer([], seen), weak_icon, [icon(0, "Share", (20, 20, 80, 80))])
    assert result.verdict == "fails"
    assert '- icon "Share": 1.67 to 1' in seen[0].prompt            # the model is told, not asked
    assert result.to_dict()["part_failures"][0]["name"] == "Share"
    findings = findings_of(result, "Home")
    assert [(f.kind, f.severity) for f in findings] == [("icon_contrast", "serious")]
    faint = review(reviewer([], []), drawn([("outline", (20, 100, 380, 160), (225, 225, 225))]),
                   [field(0, "Search", (20, 100, 380, 160))])
    assert faint.verdict == "check"
    note = findings_of(faint, "Search")
    assert [(f.kind, f.severity) for f in note] == [("field_contrast", "minor")]
    assert "may not see where to type" in note[0].detail
    bare = review(reviewer([], []), drawn([]), [field(0, "Search", (20, 100, 380, 160))])
    assert (bare.verdict, findings_of(bare, "Search")) == ("passes", [])
    assert set(COLOURS.rules) >= {"icon_contrast", "field_contrast"}
    assert COLOURS.rules["icon_contrast"] == ("1.4.11",)


def test_a_fields_underline_is_found_where_it_is_drawn_not_only_on_its_edge() -> None:
    """A classic Android field draws its underline a few pixels above the bottom of its
    box. The ring along the edge misses it; the line is looked for in the bottom band."""
    pytest.importorskip("PIL.Image")
    boxes = {"inset": (20, 100, 380, 160), "faint inset": (20, 200, 380, 260),
             "boxed": (20, 300, 380, 360)}
    png = drawn([("inset", boxes["inset"], (40, 40, 200)),
                 ("inset", boxes["faint inset"], (215, 215, 215)),
                 ("outline", boxes["boxed"], (110, 110, 110))])
    found = {p.name: p for p in measure_parts(
        png, [field(i, name, bounds) for i, (name, bounds) in enumerate(boxes.items())])}
    assert found["inset"].passes
    assert found["inset"].ratio == pytest.approx(ratio((40, 40, 200), (255, 255, 255)), 0.01)
    assert found["inset"].colour == "#2828c8"
    assert not found["faint inset"].passes                      # found, and too pale
    assert found["faint inset"].ratio > 1.3
    assert found["boxed"].passes                                 # a border still counts


def test_a_fields_hint_is_measured_above_its_underline() -> None:
    """The underline is not the hint's ink, and does not make the hint look tall."""
    pytest.importorskip("PIL.Image")
    bounds = (20, 100, 380, 160)
    png = drawn([("hint", bounds, (170, 170, 170)), ("inset", bounds, (30, 30, 30))])
    found = measure(png, [field(0, "Search", bounds)], points_per_pixel=1.0)
    assert [(m.text_colour, m.needed, m.passes) for m in found] == [("#aaaaaa", 4.5, False)]
    plain = measure(png, [el(0, "Search", clickable=False, bounds=bounds)],
                    points_per_pixel=1.0)                        # not a field: no line looked for
    assert plain[0].text_colour == "#1e1e1e"


def sheet_screen() -> tuple[bytes, list[Element]]:
    """A page dimmed beneath an open bottom sheet: the shade has no element of its own."""
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.open(io.BytesIO(picture((120, 120, 120), [((20, 100, 380, 140), (60, 60, 60))])))
    pen = draw.Draw(img)                                         # above: dimmed page text
    pen.rectangle((0, 500, 399, 799), fill=(255, 255, 255))      # the sheet
    for y in range(606, 634, 8):
        pen.rectangle((26, y, 374, y + 3), fill=(150, 150, 150))   # its faint text
    out = io.BytesIO()
    img.save(out, format="PNG")
    page = el(0, "Page text", clickable=False, bounds=(20, 100, 380, 140))
    shade = Element(index=1, cls="android.view.View", resource_id="app:id/touch_outside",
                    clickable=True, bounds=(0, 0, 400, 800))
    sheet = Element(index=2, cls="android.widget.FrameLayout",
                    resource_id="app:id/design_bottom_sheet", bounds=(0, 500, 400, 800))
    text = el(3, "Sheet text", clickable=False, bounds=(20, 600, 380, 640))
    return out.getvalue(), [page, shade, sheet, text]


def test_only_the_open_sheet_is_measured_and_the_page_beneath_is_handed_on() -> None:
    png, elements = sheet_screen()
    found = {m.text: m for m in measure(png, elements, points_per_pixel=1.0)}
    assert (found["Page text"].hidden, found["Page text"].passes) == (True, True)
    assert (found["Sheet text"].hidden, found["Sheet text"].passes) == (False, False)
    page, _, _, text = elements
    alone = measure(png, [page, text], points_per_pixel=1.0)     # no sheet: both measured
    assert [(m.text, m.hidden, m.passes) for m in alone] == [
        ("Page text", False, False), ("Sheet text", False, False)]


def test_an_open_layer_is_known_by_its_id_its_drawer_or_a_wordless_cover() -> None:
    page = el(0, "Page", clickable=False, bounds=(20, 100, 380, 140))
    size = (400, 800)
    dialog = Element(index=1, cls="android.widget.LinearLayout",
                     resource_id="android:id/parentPanel", bounds=(40, 200, 360, 500))
    assert beneath([page, dialog], size) == {0}
    layout = Element(index=1, cls="androidx.drawerlayout.widget.DrawerLayout",
                     bounds=(0, 0, 400, 800))
    content = Element(index=2, cls="android.widget.FrameLayout", bounds=(0, 0, 400, 800))
    words = el(3, "Article", clickable=False, bounds=(20, 300, 380, 340))
    drawer = Element(index=4, cls="android.widget.FrameLayout", bounds=(100, 0, 400, 800))
    item = el(5, "Contents", bounds=(120, 100, 380, 140))
    opened = [page, layout, content, words, drawer, item]
    assert on_top(opened, size) == 4
    assert beneath(opened, size) == {0, 3}                       # not its containers
    assert beneath([page, layout, content, words], size) == set()   # closed: not there
    toolbar = el(6, "Title", clickable=False, bounds=(0, 0, 400, 60))
    assert on_top([page, layout, content, drawer, item, toolbar], size) is None  # not one
    cover = Element(index=1, cls="android.view.View", clickable=True, bounds=(0, 0, 400, 800))
    assert beneath([page, cover, item], size) == {0}
    assert beneath([page, cover], size) == set()                 # nothing drawn after it
    named = Element(index=1, cls="android.view.View", desc="Close", clickable=True,
                    bounds=(0, 0, 400, 800))
    assert beneath([page, named, item], size) == set()           # it has words: not a shade


def test_a_part_beneath_an_open_sheet_is_not_measured() -> None:
    pytest.importorskip("PIL.Image")
    png = drawn([("plus", (20, 20, 80, 80), (200, 200, 200))])
    share = icon(0, "Share", (20, 20, 80, 80))
    sheet = Element(index=1, cls="android.widget.FrameLayout",
                    resource_id="app:id/design_bottom_sheet", bounds=(0, 500, 400, 800))
    assert [p.name for p in measure_parts(png, [share])] == ["Share"]
    assert measure_parts(png, [share, sheet]) == []


def test_clear_text_beside_an_open_panel_is_still_measured_and_only_a_fail_is_held_back() -> None:
    """A panel may draw no shade (Wikipedia's Contents): code cannot tell. Text that is
    clear enough even so is measured as ever; only one that would fail is handed on."""
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.new("RGB", (400, 800), (255, 255, 255))
    pen = draw.Draw(img)
    for y in range(106, 134, 8):
        pen.rectangle((26, y, 374, y + 3), fill=(0, 0, 0))          # black on white: clear
    for y in range(206, 234, 8):
        pen.rectangle((26, y, 374, y + 3), fill=(190, 190, 190))    # faint
    out = io.BytesIO()
    img.save(out, format="PNG")
    clear = el(0, "Clear page text", clickable=False, bounds=(20, 100, 380, 140))
    faint = el(1, "Faint page text", clickable=False, bounds=(20, 200, 380, 240))
    sheet = Element(index=2, cls="android.widget.FrameLayout",
                    resource_id="app:id/design_bottom_sheet", bounds=(0, 500, 400, 800))
    found = {m.text: m for m in measure(out.getvalue(), [clear, faint, sheet],
                                        points_per_pixel=1.0)}
    assert (found["Clear page text"].hidden, found["Clear page text"].passes) == (False, True)
    assert (found["Faint page text"].hidden, found["Faint page text"].passes) == (True, True)


def test_a_two_pane_screen_is_not_taken_for_an_open_drawer() -> None:
    """A list beside a detail pane, both always shown, has a drawer's shape: as tall as
    the DrawerLayout, at one side, 60% of its width, with what follows inside it. But
    nothing of the page lies under it, so it is no drawer, and a fail beside it counts."""
    size = (1000, 800)
    layout = Element(index=0, cls="androidx.drawerlayout.widget.DrawerLayout",
                     bounds=(0, 0, 1000, 800))
    content = Element(index=1, cls="android.widget.LinearLayout", bounds=(0, 0, 1000, 800))
    lists = Element(index=2, cls="androidx.recyclerview.widget.RecyclerView",
                    bounds=(0, 0, 400, 800))
    row = el(3, "Inbox", bounds=(0, 100, 400, 160))
    detail = Element(index=4, cls="android.widget.FrameLayout", bounds=(400, 0, 1000, 800))
    body = el(5, "Message body", clickable=False, bounds=(420, 100, 980, 140))
    panes = [layout, content, lists, row, detail, body]
    assert on_top(panes, size) is None
    assert beneath(panes, size) == set()
    # The same shape that the page reaches in under is a drawer over it...
    under = el(3, "Inbox", bounds=(0, 100, 1000, 160))
    assert on_top([layout, content, lists, under, detail, body], size) == 4
    # ...and so is one named as a drawer, when the page beneath is not reported at all.
    named = Element(index=4, cls="com.google.android.material.navigation.NavigationView",
                    bounds=(400, 0, 1000, 800))
    assert on_top([layout, content, named, body], size) == 2
    by_id = Element(index=4, cls="android.widget.FrameLayout",
                    resource_id="app:id/drawer_panel", bounds=(400, 0, 1000, 800))
    assert on_top([layout, content, by_id, body], size) == 2
    assert on_top([layout, content, detail, body], size) is None


def test_a_faint_text_beside_a_two_pane_detail_is_failed_not_held_back() -> None:
    image = pytest.importorskip("PIL.Image")
    draw = pytest.importorskip("PIL.ImageDraw")
    img = image.new("RGB", (1000, 800), (255, 255, 255))
    pen = draw.Draw(img)
    for y in range(106, 134, 8):
        pen.rectangle((26, y, 374, y + 3), fill=(190, 190, 190))    # faint, in the list
    out = io.BytesIO()
    img.save(out, format="PNG")
    layout = Element(index=0, cls="androidx.drawerlayout.widget.DrawerLayout",
                     bounds=(0, 0, 1000, 800))
    content = Element(index=1, cls="android.widget.LinearLayout", bounds=(0, 0, 1000, 800))
    faint = el(2, "Faint list text", clickable=False, bounds=(20, 100, 380, 140))
    detail = Element(index=3, cls="android.widget.FrameLayout", bounds=(400, 0, 1000, 800))
    found = {m.text: m for m in measure(out.getvalue(), [layout, content, faint, detail],
                                        points_per_pixel=1.0)}
    assert (found["Faint list text"].hidden, found["Faint list text"].passes) == (False, False)


def test_an_articles_own_web_view_is_not_taken_for_a_shade() -> None:
    """Wikipedia's article is a web view one taps in: clickable, with no words, over
    nearly the whole screen, with the page's action bar drawn after it. It is the page,
    not a shade, so a fail in it counts. The shade behind a sheet (a plain view, with the
    sheet drawn after it) still counts."""
    size = (1080, 2400)
    layout = Element(index=5, cls="androidx.drawerlayout.widget.DrawerLayout",
                     bounds=(0, 63, 1080, 2337))
    article = Element(index=10, cls="android.webkit.WebView", clickable=True,
                      resource_id="org.wikipedia:id/page_web_view", bounds=(0, 63, 1080, 2337))
    actions = Element(index=11, cls="android.widget.FrameLayout",
                      resource_id="org.wikipedia:id/page_actions_tab_container",
                      bounds=(0, 2148, 1080, 2337))
    save = el(13, "Save", bounds=(0, 2148, 216, 2337))
    assert on_top([layout, article, actions, save], size) is None
    page = el(0, "Page", clickable=False, bounds=(20, 100, 380, 140))
    shade = Element(index=1, cls="android.view.View", clickable=True, bounds=(0, 0, 1080, 2400))
    sheet = Element(index=2, cls="android.widget.FrameLayout", bounds=(0, 1695, 1080, 2400))
    item = el(3, "Log in", bounds=(0, 1706, 1080, 1832))
    assert on_top([page, shade, sheet, item], size) == 1
    scroller = Element(index=1, cls="android.widget.ScrollView", clickable=True,
                       bounds=(0, 0, 1080, 2400))
    assert on_top([page, scroller, sheet, item], size) is None   # a scrolling page
    same = Element(index=2, cls="android.widget.FrameLayout", bounds=(0, 0, 1080, 2400))
    assert on_top([page, shade, same, item], size) is None       # nothing smaller after it

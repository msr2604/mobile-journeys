"""The colours part: measured contrast, colour-vision views, and the model's review."""

import io
from typing import Any

import pytest

from fakes import FakeLLM, el
from journey.colors import KINDS, luminance, measure, ratio, review, simulate
from journey.colors.vision import MATRICES
from journey.imaging import brightness, theme_of
from journey.llm import Request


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
    pen.rectangle((40, 110, 300, 135), fill=grey)        # letters 26 points tall: large
    pen.rectangle((40, 320, 300, 332), fill=grey)        # letters 13 points tall in a 60-point box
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

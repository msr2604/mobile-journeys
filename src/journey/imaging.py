"""Two small things done to a screenshot.

`shrink_to_jpeg` makes it smaller, wherever a full-size picture is more than the reader
needs: the model's copy of each screen, and the dashboard's thumbnails. It uses Pillow when
it is installed and macOS's built-in `sips` otherwise. With neither it returns None and the
caller keeps the original: slower or heavier, never wrong.

`brightness` and `theme_of` say whether a screen is light or dark, measured from its
pixels: how a walk knows which theme the app is really showing. They need Pillow; without
it the answer is "cannot say", never a guess.
"""

import importlib
import importlib.util
import io
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

JPEG_QUALITY = 80


def shrink_to_jpeg(png: bytes, max_side: int) -> bytes | None:
    """`png` as a JPEG whose longest side is at most `max_side` pixels. None when it is
    already that small, when `max_side` is 0, or when it cannot be shrunk here."""
    if max_side <= 0:
        return None
    try:
        if _has_pillow():
            return _with_pillow(png, max_side)
        return _with_sips(png, max_side)
    except Exception as err:
        log.debug("could not shrink a screenshot: %s", err)
        return None


def _has_pillow() -> bool:
    return importlib.util.find_spec("PIL") is not None


def _with_pillow(png: bytes, max_side: int) -> bytes | None:
    image_module = importlib.import_module("PIL.Image")
    image = image_module.open(io.BytesIO(png))
    scale = max_side / max(image.size)
    if scale >= 1:
        return None
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    out = io.BytesIO()
    image.convert("RGB").resize(size).save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def _with_sips(png: bytes, max_side: int) -> bytes | None:
    sips = shutil.which("sips")
    if sips is None:
        return None
    with tempfile.TemporaryDirectory(prefix="journey_img_") as tmp:
        source, target = Path(tmp) / "in.png", Path(tmp) / "out.jpg"
        source.write_bytes(png)
        done = subprocess.run(
            [sips, "-Z", str(max_side), "-s", "format", "jpeg", "-s", "formatOptions",
             str(JPEG_QUALITY), str(source), "--out", str(target)],
            capture_output=True, timeout=20, check=False)
        if done.returncode != 0 or not target.is_file():
            return None
        return target.read_bytes()


# ---- light or dark -----------------------------------------------------------------------------
LIGHT, DARK = "light", "dark"
DARK_BELOW, LIGHT_ABOVE = 0.3, 0.6       # the middle is "cannot say": a photo, a colour


def brightness(png: bytes) -> float | None:
    """How bright most of the screenshot is, 0 (black) to 1 (white): the middle value of
    all its pixels, which is the background and not the text on it. None when it cannot
    be measured here."""
    if not _has_pillow():
        return None
    try:
        image = importlib.import_module("PIL.Image").open(io.BytesIO(png))
        grey = image.convert("L").resize((48, 96))
        values = sorted(grey.tobytes())
    except Exception as err:
        log.debug("could not measure a screenshot: %s", err)
        return None
    return values[len(values) // 2] / 255 if values else None


def theme_of(png: bytes) -> str:
    """ "light" or "dark" for a screen that is plainly one of them, else "". """
    value = brightness(png)
    if value is None:
        return ""
    return DARK if value < DARK_BELOW else LIGHT if value > LIGHT_ABOVE else ""

"""Making a screenshot smaller. One function, used wherever a full-size picture is more
than the reader needs: the model's copy of each screen, and the dashboard's thumbnails.

It uses Pillow when it is installed and macOS's built-in `sips` otherwise. With neither it
returns None and the caller keeps the original: slower or heavier, never wrong.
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


def can_shrink() -> bool:
    return _has_pillow() or shutil.which("sips") is not None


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

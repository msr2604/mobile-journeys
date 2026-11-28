"""Screenshots sized for the model.

A phone screenshot is far larger than the model needs to read a screen. Sending a smaller
JPEG means less to upload and fewer tokens per turn. The full-size original is still what
gets saved for people to look at; only the model's copy is shrunk (journey.imaging).
"""

from pathlib import Path

from journey.imaging import shrink_to_jpeg


def write_for_model(png: bytes, folder: Path, stem: str, max_side: int) -> Path:
    """Write `png` into `folder` sized so its longest side is at most `max_side` pixels
    (0 = as it is). Returns the file written."""
    small = shrink_to_jpeg(png, max_side)
    target = folder / (f"{stem}.jpg" if small is not None else f"{stem}.png")
    target.write_bytes(small if small is not None else png)
    return target

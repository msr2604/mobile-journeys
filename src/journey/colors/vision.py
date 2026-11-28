"""The same screen as people with different colour vision see it.

About 1 in 12 men and 1 in 200 women see colours differently. The common kinds:

- protan: red is weak or missing (reds look dark and brownish; red and green merge)
- deutan: green is weak or missing (the most common; red and green merge)
- tritan: blue is weak or missing (rare; blue and green, yellow and pink merge)
- no colour: only light and dark (rare; also what a greyscale or night-filter phone shows)

`simulate` turns a screenshot into what each of these sees, using the published matrices
of Machado, Oliveira and Fernandes (2009) for a complete loss of one colour sensor. A
screen that still works in all four does not depend on colour to be understood.

The matrices are applied to the picture's stored values, a common simplification that is
close enough to judge "can these two still be told apart", not a medical simulation.
Needs Pillow; without it there are no simulations and the review uses the original only.
"""

import importlib
import importlib.util
import io

KINDS = ("protan", "deutan", "tritan", "no colour")
WHO = {
    "protan": "people with weak or no red vision (protanopia)",
    "deutan": "people with weak or no green vision (deuteranopia), the most common kind",
    "tritan": "people with weak or no blue vision (tritanopia)",
    "no colour": "people who see no colour, or a phone set to greyscale",
}
# rows: what the simulated red, green and blue are made of (r, g, b, offset)
MATRICES = {
    "protan": (0.152286, 1.052583, -0.204868, 0,
               0.114503, 0.786281, 0.099216, 0,
               -0.003882, -0.048116, 1.051998, 0),
    "deutan": (0.367322, 0.860646, -0.227968, 0,
               0.280085, 0.672501, 0.047413, 0,
               -0.011820, 0.042940, 0.968881, 0),
    "tritan": (1.255528, -0.076749, -0.178779, 0,
               -0.078411, 0.930809, 0.147602, 0,
               0.004733, 0.691367, 0.303900, 0),
}


def can_simulate() -> bool:
    return importlib.util.find_spec("PIL") is not None


def simulate(png: bytes, kind: str, max_side: int = 900) -> bytes | None:
    """`png` as someone with `kind` colour vision sees it, as PNG bytes no larger than
    `max_side` on its longest side. None when it cannot be made here."""
    if kind not in KINDS or not can_simulate() or not png:
        return None
    try:
        image = importlib.import_module("PIL.Image").open(io.BytesIO(png)).convert("RGB")
        scale = max_side / max(image.size) if max_side else 1.0
        if scale < 1:
            image = image.resize((max(1, round(image.width * scale)),
                                  max(1, round(image.height * scale))))
        seen = image.convert("L").convert("RGB") if kind == "no colour" \
            else image.convert("RGB", MATRICES[kind])
        out = io.BytesIO()
        seen.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None

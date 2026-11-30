"""The words a screen alone draws, for any toolkit whose screens the phone does not name.

Android names the activity in front, not the Compose destination or the Flutter route
inside it. A toolkit reader gathers who draws which words (each screen's code, and the code
of everything it calls); the words drawn by exactly one screen, and by no code outside the
screens, are that screen's own. When one of them is on the phone's screen, that screen is
showing (journey.coverage.text). Words with a placeholder (`%1$s`, `%@`, `{name}`), keys and very
short words are left out: they say nothing about which screen is up.
"""

import re

MIN_LENGTH = 4           # shorter words ("OK", "Map") are too likely to be drawn anywhere
OUTSIDE = ""             # the holder for code outside every screen
_PLACEHOLDER = re.compile(r"%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?[a-zA-Z%@]|\{\w*\}")
# a key, an id, a colour or a pattern, not words: "home.starredStops", "arrivals_board"
_CODE_LIKE = re.compile(r"\S*[_.#:/@\\]\S*|[a-z]+[A-Z]\w*")


def normal(text: str) -> str:
    """Text as grouped when telling whose a word is: case and runs of spaces do not count,
    so "Settings" and "SETTINGS" drawn by two screens are nobody's own."""
    return " ".join(text.split()).casefold()


def as_drawn(text: str) -> str:
    """Text as compared with the phone's screen: runs of spaces do not count, case does.
    Words the app gets from a server often repeat an app's own words in another case
    ("Nutrient levels" for "Nutrient Levels"), so a match must be exact."""
    return " ".join(text.split())


def usable(text: str) -> bool:
    """Long enough, with letters, no placeholder, and not a key or an id."""
    return (len(normal(text)) >= MIN_LENGTH and not _PLACEHOLDER.search(text)
            and any(ch.isalpha() for ch in text) and not _CODE_LIKE.fullmatch(text.strip()))


def own_words(drawers: dict[str, set[str]], spelled: dict[str, str]) -> dict[str, list[str]]:
    """Each screen -> the words only it draws, in a fixed order.

    `drawers`: a word as compared (`normal`) -> who draws it (screens, `OUTSIDE` for any
    other code). `spelled`: a word as compared -> how it is written on screen; a word with
    no spelling (a literal that is never put on screen) is nobody's."""
    texts: dict[str, list[str]] = {}
    for key, holders in sorted(drawers.items()):
        if (key in spelled and len(holders) == 1 and OUTSIDE not in holders
                and usable(spelled[key])):
            texts.setdefault(next(iter(holders)), []).append(spelled[key])
    return texts

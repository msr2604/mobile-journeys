"""What code can tell about a translated screen from its texts alone.

Two things, both without a model:

- `leftovers(texts)`: text that was never meant to be shown: a format placeholder that
  was not filled in ("%s", "%1$d", "{0}", "{name}"). These are certain.
- `maybe_keys(texts)`: texts that look like the key of a string shown instead of the
  string ("settings_title", "home.header.title"). A web address, a file name or a user
  name looks the same ("en.wikipedia.org", "john_doe"), so these are places to look.
- `same_as(texts, reference)`: texts that are word for word what the app shows in its
  first language. Many are innocent (a name, a number, content written by others, a word
  that is the same in both languages), so these are places to look, not findings.

It also knows which languages are written right to left (`right_to_left`), where a screen
is expected to be mirrored.
"""

import re

# A placeholder stands alone. "%d0%a0" is a web address, "100%sure" a typing slip and
# "{x}" a letter in a formula: none of them is a string nobody filled in.
PLACEHOLDER = re.compile(
    r"(?<![\w%])%(\d+\$)?[sd@f](?![A-Za-z0-9])"   # %s  %1$s  %d  %@
    r"|\{\d+\}"                          # {0}
    r"|\{\{?[a-z][A-Za-z0-9_]+\}?\}"     # {name}  {{name}}
    r"|@string/\w+"                      # @string/app_name
    r"|\$\{[A-Za-z_]\w*\}")              # ${name}
KEY = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+){1,}|[a-z][a-z0-9]*(\.[a-z][a-z0-9_]*){2,}")
WORD = re.compile(r"[^\W\d_]{3,}")       # three letters or more, in any script
RTL = frozenset({"ar", "he", "iw", "fa", "ur", "ps", "sd", "yi", "dv", "ckb", "ug"})
MAX_SAME = 25


def leftovers(texts: list[str]) -> list[tuple[str, str]]:
    """(kind, the text) for each text that shows a placeholder nobody filled in."""
    return [("placeholder", text) for text in texts if PLACEHOLDER.search(text)]


def maybe_keys(texts: list[str]) -> list[str]:
    """The texts shaped like a string's key. Shape alone does not tell a key from a web
    address or a user name: a person or a model has to look."""
    return [t for t in texts if KEY.fullmatch(t.strip()) and not PLACEHOLDER.search(t)][:MAX_SAME]


def same_as(texts: list[str], reference: set[str] | frozenset[str]) -> list[str]:
    """The texts that also appear, word for word, in the app's first language."""
    return [t for t in texts if t in reference and WORD.search(t)][:MAX_SAME]


def right_to_left(language: str) -> bool:
    return language.split("-", maxsplit=1)[0].lower() in RTL

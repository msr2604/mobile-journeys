"""Which of the app's code screens is showing, read from Android itself.

`dumpsys activity top` lists the app's resumed activity and its fragments. A fragment counts
as showing when it is resumed (androidx state 7), not hidden, and its root view is visible:
apps often keep two resumed fragments and swap them by view visibility.

This is the referee for coverage. Its answers go to the step log only; the explorer's model
never sees them, so the measurement cannot leak into what is being measured.
"""

import re

_RESUMED = "7"
_FRAGMENT = re.compile(r"^(\s*)(?:#\d+: )?([A-Z]\w*)\{[0-9a-f]+\}")
_ROOT_VIEW = re.compile(r"\bmView=\S+\{[0-9a-f]+ ([VGI])")     # Visible, Gone or Invisible


def parse_showing(dump: str, package: str) -> tuple[str, ...]:
    """Class names of the app's resumed activity and visible fragments, outermost first."""
    activity = re.search(rf"ACTIVITY {re.escape(package)}/(\S+)", dump)
    if not activity:
        return ()
    names = [activity.group(1).rsplit(".", 1)[-1]]
    block = dump[activity.end():]
    cut = block.find("\n  ACTIVITY ")
    block = block if cut < 0 else block[:cut]

    name, depth, state, hidden, view_seen = "", 0, "", False, False
    hidden_depths: list[int] = []        # depths of hidden fragments we are inside of

    def flush() -> None:
        if name and hidden:
            hidden_depths.append(depth)
        if name and state == _RESUMED and not hidden and name not in names:
            names.append(name)

    for line in block.splitlines():
        header = _FRAGMENT.match(line)
        if header and not header.group(2).endswith("Manager"):
            if "Added Fragments" in line or line.strip().startswith("#"):
                continue                 # summary lists repeat what was already read
            flush()
            depth = len(header.group(1))
            while hidden_depths and hidden_depths[-1] >= depth:
                hidden_depths.pop()      # we left the hidden fragment's children
            name, state, hidden, view_seen = header.group(2), "", bool(hidden_depths), False
            continue
        if not name:
            continue
        found = re.search(r"\bmState=(\d+)", line)
        if found and not state:
            state = found.group(1)
        if "mHidden=true" in line:
            hidden = True
        view = _ROOT_VIEW.search(line)
        if view and not view_seen:       # the first mView after the header is its own
            view_seen = True
            if view.group(1) in "GI":
                hidden = True
    flush()
    return tuple(names)

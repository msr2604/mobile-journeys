"""One turn of the explorer: what the model may answer, as typed and bounded data."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from journey.book import OPS_SCHEMA, JourneyOp, Stopped, parse_ops


class ActionType(StrEnum):
    TAP = "tap"
    LONG_PRESS = "long_press"
    TYPE = "type"
    CLEAR = "clear"                    # empty a text field that holds text; sends nothing
    SCROLL = "scroll"
    BACK = "back"
    WAIT = "wait"
    RESTART = "restart"


class JourneyState(StrEnum):
    WORKING = "working"                # keep going
    COMPLETED = "completed"            # this screen shows the journey's result
    BLOCKED = "blocked"                # the next step is off limits (sign-in, pay, publish)
    NOT_AVAILABLE = "not_available"    # the app does not offer this
    STOPPED = "stopped"                # it cannot go on for another reason (stopped_by says)


class Worked(StrEnum):
    """The agent's own verdict on its previous action, given the screen it led to."""

    FIRST = "first"                    # there was no previous action
    YES = "yes"
    PARTLY = "partly"
    NO = "no"


# why a journey ends without its result: the reasons the agent itself may give. The move
# budget and an interrupted run are code's to say.
STOP_REASONS = (Stopped.SIGN_IN, Stopped.PAYMENT, Stopped.PUBLISHING, Stopped.GUARD,
                Stopped.LEFT_APP, Stopped.MISSING_DATA, Stopped.PRECONDITION,
                Stopped.NOT_OFFERED, Stopped.STUCK, Stopped.APP_ERROR, Stopped.OTHER)
DIRECTIONS = ("down", "up", "left", "right")
COORD_MAX = 1000                       # x, y are given in 0..1000 of the screenshot

TURN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["screen", "last_result", "last_result_note", "thinking", "journey_state",
                 "journey_note", "stopped_by", "stop_note", "journey_ops", "action"],
    "properties": {
        "screen": {"type": "string", "description": "what this screen is, in a few words"},
        "last_result": {"type": "string", "enum": [w.value for w in Worked],
                        "description": "did your previous action do what you intended, "
                                       "judging by this screen? \"first\" if there was none"},
        "last_result_note": {"type": "string", "description": "one sentence: what changed on "
                                                              "the screen, or what went wrong"},
        "thinking": {"type": "string", "description": "one or two sentences: what you see "
                                                      "and why this action"},
        "journey_state": {"type": "string", "enum": [s.value for s in JourneyState]},
        "journey_note": {"type": "string", "description": "what this screen shows for the "
                                                          "journey, or why it ends here"},
        "stopped_by": {"type": "string", "enum": ["", *(r.value for r in STOP_REASONS)],
                       "description": "when the state is blocked, not_available or "
                                      "stopped: what stopped it. Empty otherwise"},
        "stop_note": {"type": "string", "description": "with stopped_by: one short sentence "
                                                       "on what exactly stopped it (needed "
                                                       "for other). Empty otherwise"},
        "journey_ops": OPS_SCHEMA,
        "action": {
            "type": "object",
            "additionalProperties": False,
            "required": ["type", "element", "x", "y", "text", "submit", "direction"],
            "properties": {
                "type": {"type": "string", "enum": [a.value for a in ActionType]},
                "element": {"type": "integer", "description": "index from the element list "
                                                              "(for type and clear: a text "
                                                              "field); -1 when none fits"},
                "x": {"type": "integer", "description": "0..1000 across the screenshot; -1 "
                                                        "when an element is given"},
                "y": {"type": "integer", "description": "0..1000 down the screenshot"},
                "text": {"type": "string", "description": "for type"},
                "submit": {"type": "boolean", "description": "for type: press Enter after "
                                                             "(search fields only)"},
                "direction": {"type": "string", "enum": ["", *DIRECTIONS],
                              "description": "for scroll: down shows what is further down"},
            },
        },
    },
}


@dataclass(frozen=True, slots=True)
class Action:
    type: ActionType
    element: int = -1
    x: int = -1
    y: int = -1
    text: str = ""
    submit: bool = False
    direction: str = ""

    def describe(self, label: str = "") -> str:
        said = " ".join(label.split()).replace('"', "'")[:40]     # one line, its own quotes
        target = f'"{said}"' if label else (
            f"element {self.element}" if self.element >= 0 else f"({self.x},{self.y})")
        match self.type:
            case ActionType.TAP:
                return f"tap {target}"
            case ActionType.LONG_PRESS:
                return f"long-press {target}"
            case ActionType.TYPE:
                return f'type "{self.text[:40]}" in {target}' + (" and search" if self.submit
                                                                else "")
            case ActionType.CLEAR:
                return f"clear the text in {target}"
            case ActionType.SCROLL:
                return f"scroll {self.direction or 'down'}"
            case ActionType.BACK:
                return "go back"
            case ActionType.WAIT:
                return "wait"
            case ActionType.RESTART:
                return "reopen the app"


@dataclass(frozen=True, slots=True)
class Turn:
    screen: str
    thinking: str
    state: JourneyState
    note: str
    ops: tuple[JourneyOp, ...]
    action: Action
    worked: Worked = Worked.FIRST
    result_note: str = ""
    stopped_by: str = ""
    stop_note: str = ""

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> "Turn":
        """Typed turn from the model's JSON. Raises ValueError when it cannot be used."""
        action = raw.get("action")
        if not isinstance(action, dict):
            raise ValueError("the answer has no action")
        try:
            kind = ActionType(str(action.get("type")))
            state = JourneyState(str(raw.get("journey_state", "working")))
        except ValueError as err:
            raise ValueError(f"unknown action or state: {err}") from err
        direction = action.get("direction") or ""
        return cls(
            screen=_text(raw.get("screen"), 80),
            thinking=_text(raw.get("thinking"), 400),
            state=state,
            note=_text(raw.get("journey_note"), 300),
            ops=tuple(parse_ops(raw.get("journey_ops"))),
            action=Action(
                type=kind, element=_int(action.get("element")), x=_int(action.get("x")),
                y=_int(action.get("y")), text=_text(action.get("text"), 200),
                submit=bool(action.get("submit")),
                direction=direction if direction in DIRECTIONS else ""),
            worked=_enum(Worked, raw.get("last_result"), Worked.FIRST),
            result_note=_text(raw.get("last_result_note"), 200),
            stopped_by=_reason(raw.get("stopped_by")),
            stop_note=_text(raw.get("stop_note"), 200),
        )


def _enum[E: StrEnum](kind: type[E], value: Any, default: E) -> E:
    try:
        return kind(str(value))
    except ValueError:
        return default


def _reason(value: Any) -> str:
    """A stop reason the agent may give; anything else it wrote is "other"."""
    if not value:
        return ""
    reason = _enum(Stopped, value, Stopped.OTHER)
    return reason.value if reason in STOP_REASONS else Stopped.OTHER.value


def _text(value: Any, limit: int) -> str:
    """The model's text on one line. Characters that cannot be printed are dropped: a
    NUL in typed text would end the command that types it, with an error."""
    if not isinstance(value, str):
        return ""
    plain = "".join(c for c in value if c.isprintable() or c.isspace())
    return " ".join(plain.split())[:limit]


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else -1

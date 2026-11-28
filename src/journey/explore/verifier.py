"""A second look at "completed".

Agents over-claim: they stop a step early, on the wrong item, or with a dialog still open,
and say "done". So the explorer's claim is checked by a separate model call that sees only
the journey and the last screenshots of the walk, not the agent's reasoning. A journey is
"completed" only when that check confirms it; otherwise it is "unverified", with the reason.

The check uses the same model as the agent, in a fresh context. That removes the agent's
own story from the judgement; it does not remove blind spots the model itself has.
"""

from dataclasses import dataclass

from journey.book import Journey
from journey.explore import prompts
from journey.llm import LLM, Request, ask_with_retry

MAX_SHOTS = 4                    # the last screens of the walk are the ones that show a result


@dataclass(frozen=True, slots=True)
class Verdict:
    confirmed: bool
    reason: str
    cost_usd: float = 0.0


class Verifier:
    def __init__(self, llm: LLM, max_shots: int = MAX_SHOTS) -> None:
        self._llm = llm
        self.max_shots = max_shots

    def check(self, journey: Journey, shots: list[tuple[str, bytes]]) -> Verdict:
        """`shots`: (caption, PNG) for the walk's screenshots, oldest first."""
        last = shots[-self.max_shots:]
        if not last:
            return Verdict(False, "there are no screenshots to check")
        reply = ask_with_retry(self._llm, Request(
            system=prompts.VERIFY_SYSTEM,
            prompt=prompts.verify_prompt(journey, [caption for caption, _ in last]),
            schema=prompts.VERIFY_SCHEMA, images=tuple(png for _, png in last)))
        verdict = str(reply.data.get("verdict", ""))
        reason = " ".join(str(reply.data.get("reason", "")).split())[:300]
        return Verdict(verdict == "confirmed", reason or verdict or "no answer",
                       reply.cost_usd)

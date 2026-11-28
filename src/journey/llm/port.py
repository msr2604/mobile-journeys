"""What journey needs from a model, and nothing about how it is reached.

Research and exploration depend on this small interface only, so tests script the answers
and another provider can be added without touching them.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from journey.errors import LLMError, PlanLimitError


@dataclass(frozen=True, slots=True)
class Request:
    system: str
    prompt: str
    schema: dict[str, Any]                  # JSON schema the answer must match
    images: tuple[bytes, ...] = ()          # PNG screenshots to look at
    web: bool = False                       # may search and read the public web
    blocked_domains: tuple[str, ...] = ()   # never fetched (with web=True)
    # The part of the prompt that rarely changes between calls (the journey list). It is
    # sent first, before the screenshots, so repeated calls read it from the cache.
    prefix: str = ""


@dataclass(frozen=True, slots=True)
class Reply:
    data: dict[str, Any]
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0
    cost_usd: float = 0.0                   # at API list prices, as the model's tool reports it


class LLM(Protocol):
    def ask(self, request: Request) -> Reply:
        """One structured answer. Raises LLMError (or PlanLimitError) when there is none."""
        ...


def ask_with_retry(llm: LLM, request: Request, tries: int = 2) -> Reply:
    """Ask again after a failed call or an unusable answer; a plan limit is never retried."""
    last: LLMError | None = None
    for _ in range(max(1, tries)):
        try:
            return llm.ask(request)
        except PlanLimitError:
            raise
        except LLMError as err:
            last = err
    assert last is not None  # noqa: S101 - the loop ran at least once
    raise last

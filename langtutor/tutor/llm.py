"""The LLM behind the tutor: Claude Haiku through the Anthropic SDK.

One call per feature, each with a fixed reply shape (structured output), so replies
can be checked and shown without parsing free text. Every call is logged with its
token counts and cost (tutor_log), and a monthly budget stops calls before the bill
goes past it.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, TypeVar

from pydantic import BaseModel

from langtutor.engine.store import Store

log = logging.getLogger(__name__)

MODEL = "claude-haiku-5-5"
# US$ per million tokens (input, output), for prompts up to 100K tokens.
PRICES = {"claude-haiku-5-5": (0.10, 0.50)}
DEFAULT_MONTHLY_BUDGET = 5.0  # US$; the whole project has $5-10 a month (Azure is on the free tier)

T = TypeVar("T", bound=BaseModel)


class TutorUnavailable(RuntimeError):
    """The tutor can't answer right now; the message is fit to show the learner."""


class LLM:
    def __init__(self, store: Store, model: str = MODEL, monthly_budget: float | None = None,
                 client: Any = None) -> None:
        self.store = store
        self.model = model
        self.monthly_budget = (monthly_budget if monthly_budget is not None
                               else float(os.environ.get("LANGTUTOR_LLM_BUDGET", DEFAULT_MONTHLY_BUDGET)))
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(timeout=30.0)  # key from ANTHROPIC_API_KEY (.env)
        return self._client

    def spent_this_month(self) -> float:
        now = datetime.now(timezone.utc)
        return self.store.tutor_cost_since(now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))

    def parse(self, kind: str, system: str, user: str, schema: type[T], *, session_id: int | None = None,
              request: Any = None, max_tokens: int = 4000, effort: str = "low", think: bool = True) -> T:
        """One request with a structured reply; returns the validated reply."""
        if self.spent_this_month() >= self.monthly_budget:
            raise TutorUnavailable("The tutor's monthly budget is used up. It starts again next month.")
        import anthropic

        try:
            r = self.client.messages.parse(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
                output_config={"effort": effort},
                **({} if think else {"thinking": {"type": "disabled"}}),
            )
        except anthropic.AuthenticationError as e:
            log.error("Anthropic API key rejected: %s", e)
            raise TutorUnavailable("The tutor's API key isn't working. Check ANTHROPIC_API_KEY in .env.") from e
        except anthropic.RateLimitError as e:
            raise TutorUnavailable("The tutor is busy. Try again in a moment.") from e
        except anthropic.APIConnectionError as e:
            raise TutorUnavailable("Can't reach the tutor (no internet?). The lesson still works.") from e
        except anthropic.APIStatusError as e:
            if "credit balance" in str(e).lower():
                log.error("Anthropic API credits used up: %s", e)
                raise TutorUnavailable("The tutor's API credits have run out. Add more in the Anthropic "
                                       "Console under Billing. The lesson still works.") from e
            log.error("Anthropic API error %s: %s", e.status_code, e)
            raise TutorUnavailable("The tutor had a problem answering. Try again.") from e

        cost = self._cost(r.usage)
        reply = r.parsed_output if r.stop_reason not in ("refusal", "max_tokens") else None
        self.store.log_tutor(
            session_id=session_id, kind=kind, model=self.model,
            request=json.dumps(request, ensure_ascii=False) if request is not None else None,
            response=reply.model_dump_json() if reply is not None else json.dumps({"stop_reason": r.stop_reason}),
            input_tokens=r.usage.input_tokens, output_tokens=r.usage.output_tokens, cost_usd=cost,
        )
        if r.stop_reason == "refusal":
            raise TutorUnavailable("The tutor can't help with that one.")
        if reply is None:
            raise TutorUnavailable("The tutor's answer came out incomplete. Try asking a shorter question.")
        return reply

    def _cost(self, usage: Any) -> float:
        price_in, price_out = PRICES.get(self.model, (0.0, 0.0))
        tokens_in = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        return (tokens_in * price_in + (usage.output_tokens or 0) * price_out) / 1_000_000

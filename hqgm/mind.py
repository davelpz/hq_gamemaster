"""The link to the AI that speaks as Zargon (issue #105, step 2): one question, one structured answer.

:class:`Mind` is all the rest of the game knows about it: "ask this, get JSON of this shape back, and what it cost".
:class:`ClaudeMind` is the one implementation, on the official Anthropic SDK; another provider would be another class
here, and tests use a fake one. Nothing outside this module imports the SDK or knows a model's name.

What it does not own: what is asked and what the answer may do (hqgm.rules.brief), his character
(data/zargon_character.md), or when he is asked and how long the table waits (hqgm.zargon_voice).

Credentials are never stored, logged or sent to a browser. They are looked for in this order:
1. ``HQGM_ANTHROPIC_API_KEY``, a key for this game alone. Its own name on purpose: a plain ANTHROPIC_API_KEY on the
   computer would also be picked up by other programs (Claude Code, for one), which would then spend on it.
2. Whatever the SDK finds by itself: ANTHROPIC_API_KEY, or a sign-in made with ``ant auth login``.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from anthropic import AsyncAnthropic
    from anthropic.types.beta import BetaMessage

log = logging.getLogger("hqgm.mind")

KEY_VARIABLE = "HQGM_ANTHROPIC_API_KEY"
# A request that takes longer is given up (the table stopped waiting long before: hqgm.zargon_voice.LIMIT).
TIMEOUT = 40.0
# Room for thinking and the answer together. A ceiling, not a target: only what is used is paid for.
MAX_TOKENS = 8000
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass(frozen=True)
class Model:
    """A model the Settings screen offers. Prices in dollars per million tokens."""
    id: str
    label: str
    price_in: float
    price_out: float
    # If the model's safety check declines a request (a villain's threats may look worse than they are), the API
    # asks another model by itself. Claude Haiku 5.5 has no such fallback.
    fallbacks: bool = True
    # One short line in character: more thinking costs waiting time at the table.
    effort: Literal["low", "medium", "high"] = "low"


MODELS: dict[str, Model] = {
    "opus": Model("claude-opus-5-5", "Claude Opus 5.5", 4.00, 20.00),
    "sonnet": Model("claude-sonnet-5-5", "Claude Sonnet 5.5", 2.00, 10.00),
    "haiku": Model("claude-haiku-5-5", "Claude Haiku 5.5", 0.10, 0.50, fallbacks=False),
}


@dataclass(frozen=True)
class Reply:
    data: Any                 # the answer, parsed JSON
    model: str                # the model id that gave it (a fallback's, if one had to step in)
    tokens_in: int
    tokens_out: int
    cost: float               # dollars, from the price list above
    seconds: float


class MindError(Exception):
    """No answer. The message is one the players may read, without technical detail (that goes to the log)."""


class Mind(Protocol):
    def unavailable_reason(self) -> str | None:
        """Why it cannot be asked (no credentials), or None. Never goes on the network."""

    async def ask(self, model: str, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        """One answer from ``model`` (a key of MODELS) as JSON of the shape ``schema``. Raises MindError."""


class ClaudeMind:
    """Claude, through the Anthropic API."""

    def __init__(self) -> None:
        self._client: AsyncAnthropic | None = None

    def _connect(self) -> AsyncAnthropic:
        """The client, made at first use: the SDK takes a moment to import, and most tables play without it."""
        if self._client is None:
            from anthropic import AsyncAnthropic
            # One retry: a second attempt is worth it, a third comes too late for the turn.
            self._client = AsyncAnthropic(api_key=os.environ.get(KEY_VARIABLE) or None, timeout=TIMEOUT, max_retries=1)
        return self._client

    def unavailable_reason(self) -> str | None:
        try:
            c = self._connect()
        except Exception as e:             # a damaged sign-in file, say
            log.warning("no Claude client: %s", e)
            return ("The Claude sign-in on this computer cannot be read: sign in again with ant auth login, "
                    f"or set {KEY_VARIABLE}.")
        if c.api_key or c.auth_token or c.credentials:
            return None
        self._client = None                # look again next time: the player may be signing in right now
        return f"No Claude API account on this computer: set {KEY_VARIABLE}, or sign in with ant auth login."

    async def ask(self, model: str, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        why = self.unavailable_reason()
        if why:
            raise MindError(why)
        import anthropic
        m = MODELS[model]
        started = time.monotonic()
        # Thinking is left at the models' own default (adaptive). The character text is too short to be worth caching.
        options: dict[str, Any] = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if m.fallbacks else {}
        try:
            msg = await self._connect().beta.messages.create(
                model=m.id, max_tokens=MAX_TOKENS, system=system, messages=[{"role": "user", "content": prompt}],
                output_config={"effort": m.effort, "format": {"type": "json_schema", "schema": schema}},
                **options)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            self._client = None            # a new key or sign-in is found without restarting the server
            raise self._failed(e, "the Claude API did not accept this computer's key or sign-in") from e
        except anthropic.RateLimitError as e:
            raise self._failed(e, "the Claude API says too many requests, or the spending limit is reached") from e
        except anthropic.APIStatusError as e:
            reason = "the Claude account is out of credit" if "credit balance" in str(e) else "the Claude API had a problem"
            raise self._failed(e, reason) from e
        except anthropic.APIConnectionError as e:          # timeouts too
            raise self._failed(e, "the Claude API could not be reached") from e
        return self._reply(msg, m, time.monotonic() - started)

    @staticmethod
    def _failed(e: Exception, reason: str) -> MindError:
        log.warning("Claude did not answer: %s: %s", type(e).__name__, e)
        return MindError(reason)

    @staticmethod
    def _reply(msg: BetaMessage, asked: Model, seconds: float) -> Reply:
        by = next((m for m in MODELS.values() if m.id == msg.model), asked)       # a fallback's price is close enough
        cost = (msg.usage.input_tokens * by.price_in + msg.usage.output_tokens * by.price_out) / 1e6
        log.info("%s answered in %.1f s: %d tokens in, %d out, $%.4f (%s)", msg.model, seconds, msg.usage.input_tokens,
                 msg.usage.output_tokens, cost, msg.stop_reason)
        if msg.stop_reason == "refusal":                   # checked before the content, which is empty or cut short
            raise MindError("Claude would not say that line")
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            return Reply(json.loads(text), msg.model, msg.usage.input_tokens, msg.usage.output_tokens, cost, seconds)
        except ValueError as e:                            # cut off at MAX_TOKENS
            log.warning("Claude's answer is not whole (%s): %.200s", msg.stop_reason, text)
            raise MindError("Claude's answer came cut off") from e

"""One place for every model call.

Handles structured output, the thinking and effort settings that keep cost
down, prompt caching, retries, a concurrency limit, a result cache, a cost
ledger with a budget guard, and Batch API submit, poll and resume.

API facts this relies on (checked against Anthropic's docs and with
scripts/check_anthropic.py on 2 December 2026):
  - structured output goes in output_config.format; effort in output_config.effort
  - Haiku 5.5 accepts thinking={"type": "disabled"}; Sonnet 5.5 accepts "between_tools"
  - temperature is rejected, so calls are not deterministic; the cache gives reproducibility
  - thinking tokens are billed as output tokens
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from pca.store import Store

HAIKU, SONNET, OPUS = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"
MEASURED_CHARS_PER_TOKEN = 3.05  # median on real comments, scripts/check_anthropic.py
CACHE_WRITE_MULTIPLIER = 1.25    # 5-minute cache write, relative to base input
BATCH_DISCOUNT = 0.5
RETRY_MAX_TOKENS = 21000          # output room for a retried call; live calls without streaming stay under about 21,333
LONG_PROMPT_TOKENS = 100_000     # Haiku 5.5 bills 5x above this prompt size
LONG_PROMPT_MULTIPLIER = 5.0


@dataclass(frozen=True)
class ModelConfig:
    price_in: float            # dollars per million input tokens
    price_out: float           # dollars per million output tokens
    cache_read_multiplier: float
    thinking: dict | None      # the cheapest thinking setting the model accepts
    effort: str | None
    long_prompt_tier: bool = False


MODELS: dict[str, ModelConfig] = {
    HAIKU: ModelConfig(0.10, 0.50, 0.10, {"type": "disabled"}, "low", long_prompt_tier=True),
    SONNET: ModelConfig(2.00, 10.00, 0.05, {"type": "between_tools"}, "low"),
    # Opus is used only as a baseline. Its thinking cannot be turned off, so it runs at its defaults.
    OPUS: ModelConfig(4.00, 20.00, 0.05, None, None),
}


class BudgetExceeded(RuntimeError):
    """Raised before a call or batch that would pass the budget for its bucket."""


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @classmethod
    def from_api(cls, usage: Any) -> "Usage":
        read = lambda name: int(getattr(usage, name, 0) or 0)  # noqa: E731
        return cls(read("input_tokens"), read("output_tokens"),
                   read("cache_read_input_tokens"), read("cache_creation_input_tokens"))


def cost_usd(model: str, usage: Usage, batch: bool = False) -> float:
    config = MODELS[model]
    price_in, price_out = config.price_in, config.price_out
    prompt_tokens = usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens
    if config.long_prompt_tier and prompt_tokens > LONG_PROMPT_TOKENS:
        price_in, price_out = price_in * LONG_PROMPT_MULTIPLIER, price_out * LONG_PROMPT_MULTIPLIER
    dollars = (
        usage.input_tokens * price_in
        + usage.cache_write_tokens * price_in * CACHE_WRITE_MULTIPLIER
        + usage.cache_read_tokens * price_in * config.cache_read_multiplier
        + usage.output_tokens * price_out
    ) / 1e6
    return dollars * (BATCH_DISCOUNT if batch else 1.0)


@dataclass
class Request:
    """One structured call.

    system: instructions, the same for every call of this kind.
    context: material shared by many calls (for example a docket's provision list).
             It is marked for prompt caching.
    user: the part that changes per call (for example one comment).
    """

    model: str
    system: str
    user: str
    schema: dict
    purpose: str
    context: str = ""
    max_tokens: int = 4000
    model_defaults: bool = False  # True: leave thinking and effort at the model's own defaults
    expected_output_tokens: int = 600  # only used to project cost before a run

    def _settings(self) -> tuple[dict | None, str | None]:
        if self.model_defaults:
            return None, None
        config = MODELS[self.model]
        return config.thinking, config.effort

    @property
    def key(self) -> str:
        thinking, effort = self._settings()
        payload = json.dumps(
            [self.model, self.system, self.context, self.user, self.schema, self.max_tokens, thinking, effort],
            sort_keys=True, ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def params(self) -> dict:
        thinking, effort = self._settings()
        content = []
        if self.context:
            content.append({"type": "text", "text": self.context, "cache_control": {"type": "ephemeral"}})
        content.append({"type": "text", "text": self.user})
        output_config: dict = {"format": {"type": "json_schema", "schema": self.schema}}
        if effort:
            output_config["effort"] = effort
        params = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self.system,
            "messages": [{"role": "user", "content": content}],
            "output_config": output_config,
        }
        if thinking:
            params["thinking"] = thinking
        return params

    def projected_cost(self, batch: bool, expected_output_tokens: int | None = None) -> float:
        chars = len(self.system) + len(self.context) + len(self.user)
        usage = Usage(input_tokens=int(chars / MEASURED_CHARS_PER_TOKEN),
                      output_tokens=expected_output_tokens or self.expected_output_tokens)
        return cost_usd(self.model, usage, batch=batch)


@dataclass
class Result:
    key: str
    data: dict | None
    usage: Usage = field(default_factory=Usage)
    cost: float = 0.0
    cached: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.data is not None

    @property
    def cut_off(self) -> bool:
        """The answer ran into its output limit. Asking again with the same limit gives the same cut-off answer."""
        return not self.ok and "max_tokens" in (self.error or "")


def _parse(message: Any) -> dict:
    """Pull the JSON object out of a response. Raises LLMError if it is not usable."""
    stop = getattr(message, "stop_reason", None)
    if stop not in (None, "end_turn", "stop_sequence"):
        raise LLMError(f"stopped early: {stop}")
    text = "".join(getattr(b, "text", "") for b in message.content if getattr(b, "type", "") == "text")
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise LLMError(f"invalid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise LLMError("response is not a JSON object")
    return parsed


class LLM:
    def __init__(self, store: Store, *, bucket: str, budget_usd: float | None = None,
                 async_client: Any = None, client: Any = None, max_concurrency: int = 8,
                 log: Callable[[str], None] = print):
        self.store = store
        self.bucket = bucket
        self.budget_usd = budget_usd
        self.log = log
        self._async_client = async_client
        self._client = client
        self._semaphore = asyncio.Semaphore(max_concurrency)

    # Clients are created on first use so that tests and cache-only runs need no API key.
    @property
    def async_client(self):
        if self._async_client is None:
            import anthropic
            self._async_client = anthropic.AsyncAnthropic(max_retries=4)
        return self._async_client

    @property
    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(max_retries=4)
        return self._client

    # ---- budget ----
    def remaining(self) -> float | None:
        if self.budget_usd is None:
            return None
        return self.budget_usd - self.store.spent(self.bucket)

    def _check_budget(self, upcoming: float = 0.0) -> None:
        remaining = self.remaining()
        if remaining is not None and remaining - upcoming < 0:
            raise BudgetExceeded(
                f"bucket '{self.bucket}': ${self.store.spent(self.bucket):.2f} spent of "
                f"${self.budget_usd:.2f}, next step needs about ${upcoming:.2f}"
            )

    def _cached(self, request: Request) -> Result | None:
        hit = self.store.get_cached(request.key)
        if hit is None:
            return None
        return Result(request.key, hit["data"], Usage(hit["input_tokens"], hit["output_tokens"]), 0.0, cached=True)

    def _store_success(self, request: Request, data: dict, usage: Usage, cost: float, mode: str) -> Result:
        self.store.put_cached(request.key, request.model, request.purpose, data,
                              usage.input_tokens, usage.output_tokens, cost)
        self._record(request, usage, cost, mode)
        return Result(request.key, data, usage, cost)

    def _record(self, request: Request, usage: Usage, cost: float, mode: str) -> None:
        self.store.record(bucket=self.bucket, purpose=request.purpose, model=request.model, mode=mode,
                          input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                          cache_read_tokens=usage.cache_read_tokens, cache_write_tokens=usage.cache_write_tokens,
                          cost_usd=cost, key=request.key)

    # ---- live calls ----
    async def call(self, request: Request, attempts: int = 2) -> Result:
        """Run one request now. Uses the cache, retries once on unusable output, never raises on bad output.
        An answer cut off at its output limit is not retried here: the same request would be cut off again."""
        cached = self._cached(request)
        if cached:
            return cached
        error = "no attempt made"
        for _ in range(attempts):
            self._check_budget(request.projected_cost(batch=False))
            async with self._semaphore:
                message = await self.async_client.messages.create(**request.params())
            usage = Usage.from_api(message.usage)
            cost = cost_usd(request.model, usage)
            try:
                return self._store_success(request, _parse(message), usage, cost, "live")
            except LLMError as failure:
                self._record(request, usage, cost, "live-failed")  # failed attempts are still paid for
                error = str(failure)
                if "max_tokens" in error:
                    break
        return Result(request.key, None, error=error)

    async def run_all(self, requests: list[Request], batch: bool) -> tuple[dict[str, Result], list[Request]]:
        """Run requests live or as a batch, and retry once the ones that failed.

        A retry gets RETRY_MAX_TOKENS of output room, since the usual failure is a long answer cut off at its limit.
        A request that already had that much room and was cut off is not retried: the same request would be cut off
        again (on the ICE docket, four identical attempts of one listing call all stopped at 21,000 tokens). Its result
        is returned with cut_off set, so the caller can ask for less instead, for example by splitting the input.
        Results are keyed by the original requests. Returns the results and the requests that still failed; the
        caller must say so, because a step that goes on without them is incomplete.
        """
        requests = list({r.key: r for r in requests}.values())
        if not requests:
            return {}, []
        results = await (self.run_batch(requests) if batch else self.call_many(requests))
        failed = [r for r in requests if not (results.get(r.key) and results[r.key].ok)]
        hopeless = [r for r in failed if r.max_tokens >= RETRY_MAX_TOKENS and results.get(r.key) and results[r.key].cut_off]
        retry = [r for r in failed if r not in hopeless]
        if hopeless:
            self.log(f"{len(hopeless)} call(s) cut off at {RETRY_MAX_TOKENS:,} output tokens: not retried as they are")
        if retry:
            self.log(f"retrying {len(retry)} failed call(s) with up to {RETRY_MAX_TOKENS:,} output tokens")
            again = {r.key: replace(r, max_tokens=max(r.max_tokens, RETRY_MAX_TOKENS)) for r in retry}
            retried = await (self.run_batch(list(again.values())) if batch else self.call_many(list(again.values())))
            for key, request in again.items():
                if retried.get(request.key) and (retried[request.key].ok or not results.get(key)):
                    results[key] = retried[request.key]
                elif retried.get(request.key):
                    results[key].error = retried[request.key].error  # keep why the last attempt failed
            failed = [r for r in failed if not (results.get(r.key) and results[r.key].ok)]
        return results, failed

    async def call_many(self, requests: list[Request]) -> dict[str, Result]:
        unique = {r.key: r for r in requests}
        results = await asyncio.gather(*(self.call(r) for r in unique.values()))
        return {r.key: r for r in results}

    # ---- batch ----
    def projected_cost(self, requests: list[Request], batch: bool = True) -> float:
        fresh = {r.key: r for r in requests if self.store.get_cached(r.key) is None}
        return sum(r.projected_cost(batch=batch) for r in fresh.values())

    async def run_batch(self, requests: list[Request], *, poll_seconds: float = 20.0,
                        dry_run: bool = False) -> dict[str, Result]:
        """Run requests through the Batch API at half price.

        Cached requests are skipped. Requests already inside a batch that was
        submitted earlier (for example before a crash) are collected from that
        batch and not submitted again.
        """
        by_key = {r.key: r for r in requests}
        results: dict[str, Result] = {}
        for key, request in by_key.items():
            cached = self._cached(request)
            if cached:
                results[key] = cached
        waiting = {k for k in by_key if k not in results}

        resumed: dict[str, dict[str, str]] = {}
        for batch_id, items in self.store.pending_batches().items():
            relevant = {cid: key for cid, key in items.items() if key in waiting}
            if relevant:
                resumed[batch_id] = items
                waiting -= set(relevant.values())

        to_submit = [by_key[k] for k in sorted(waiting)]
        projected = sum(r.projected_cost(batch=True) for r in to_submit)
        self.log(f"batch: {len(results)} cached, {sum(len(v) for v in resumed.values())} in earlier batches, "
                 f"{len(to_submit)} to submit, projected cost ${projected:.2f}")
        if dry_run:
            return results
        if to_submit:
            self._check_budget(projected)
            items = {request.key[:40]: request.key for request in to_submit}
            batch = await asyncio.to_thread(
                self.client.messages.batches.create,
                requests=[{"custom_id": cid, "params": by_key[key].params()} for cid, key in items.items()],
            )
            self.store.save_batch(batch.id, to_submit[0].purpose, self.bucket, items)
            self.log(f"batch: submitted {batch.id}")
            resumed[batch.id] = items

        for batch_id, items in resumed.items():
            results.update(await self._collect(batch_id, items, by_key, poll_seconds))
        return results

    async def _collect(self, batch_id: str, items: dict[str, str], by_key: dict[str, Request],
                       poll_seconds: float) -> dict[str, Result]:
        while True:
            batch = await asyncio.to_thread(self.client.messages.batches.retrieve, batch_id)
            if batch.processing_status == "ended":
                break
            await asyncio.sleep(poll_seconds)
        entries = await asyncio.to_thread(lambda: list(self.client.messages.batches.results(batch_id)))
        results: dict[str, Result] = {}
        for entry in entries:
            key = items.get(entry.custom_id)
            request = by_key.get(key) if key else None
            if request is None:
                continue  # belongs to a different run that shared this batch
            if entry.result.type != "succeeded":
                results[key] = Result(key, None, error=f"batch item {entry.result.type}")
                continue
            message = entry.result.message
            usage = Usage.from_api(message.usage)
            cost = cost_usd(request.model, usage, batch=True)
            try:
                results[key] = self._store_success(request, _parse(message), usage, cost, "batch")
            except LLMError as failure:
                self._record(request, usage, cost, "batch-failed")
                results[key] = Result(key, None, usage, cost, error=str(failure))
        self.store.finish_batch(batch_id)
        self.log(f"batch: collected {batch_id}, {sum(r.ok for r in results.values())} of {len(results)} usable")
        return results

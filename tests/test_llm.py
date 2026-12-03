import asyncio

import pytest

from pca.llm import HAIKU, SONNET, LLM, BudgetExceeded, Request, Usage, cost_usd
from pca.store import Store
from tests.fakes import FakeAsyncClient, FakeBatchClient, message

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"],
          "additionalProperties": False}


def request(user="comment text", model=HAIKU, context="provisions"):
    return Request(model=model, system="instructions", context=context, user=user, schema=SCHEMA, purpose="test")


def make(tmp_path, responder=lambda params: message({"n": 1}), budget=None, batch_client=None):
    store = Store(tmp_path / "pca.db")
    client = FakeAsyncClient(responder)
    llm = LLM(store, bucket="development", budget_usd=budget, async_client=client, client=batch_client,
              log=lambda line: None)
    return store, client, llm


def test_cost_matches_published_prices():
    assert cost_usd(HAIKU, Usage(50_000, 100_000)) == pytest.approx(0.055)
    assert cost_usd(SONNET, Usage(1_000_000, 1_000_000), batch=True) == pytest.approx(6.00)
    assert cost_usd(SONNET, Usage(0, 0, cache_read_tokens=1_000_000)) == pytest.approx(0.10)
    assert cost_usd(SONNET, Usage(0, 0, cache_write_tokens=1_000_000)) == pytest.approx(2.50)
    assert cost_usd(HAIKU, Usage(150_000, 0)) == pytest.approx(150_000 * 0.50 / 1e6)  # long-prompt tier


def test_request_shape_uses_the_cheap_settings():
    haiku, sonnet = request().params(), request(model=SONNET).params()
    assert haiku["thinking"] == {"type": "disabled"} and sonnet["thinking"] == {"type": "between_tools"}
    assert haiku["output_config"]["effort"] == "low"
    assert haiku["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert "temperature" not in haiku
    context, user = haiku["messages"][0]["content"]
    assert context["cache_control"] == {"type": "ephemeral"} and "cache_control" not in user
    assert len(request(context="").params()["messages"][0]["content"]) == 1


def test_key_changes_with_any_part_of_the_request():
    keys = {request().key, request(user="other").key, request(model=SONNET).key, request(context="x").key}
    assert len(keys) == 4 and request().key == request().key


def test_call_parses_caches_and_records_cost(tmp_path):
    store, client, llm = make(tmp_path)
    first = asyncio.run(llm.call(request()))
    second = asyncio.run(llm.call(request()))
    assert first.data == {"n": 1} and not first.cached and first.cost == pytest.approx(0.0002)
    assert second.cached and second.cost == 0 and len(client.calls) == 1
    assert store.spent("development") == pytest.approx(0.0002) and store.spent("evaluation") == 0


def test_bad_output_is_retried_once_then_reported(tmp_path):
    replies = iter([message(None, text="not json"), message({"n": 7})])
    store, client, llm = make(tmp_path, responder=lambda params: next(replies))
    result = asyncio.run(llm.call(request()))
    assert result.data == {"n": 7} and len(client.calls) == 2
    assert store.spent() == pytest.approx(0.0004)  # the failed attempt was paid for too

    store, client, llm = make(tmp_path / "b", responder=lambda params: message({"n": 1}, stop_reason="max_tokens"))
    result = asyncio.run(llm.call(request()))
    assert not result.ok and result.cut_off and len(client.calls) == 1  # a cut-off answer is not asked for again here
    assert asyncio.run(llm.call(request())).cached is False  # failures are never cached


def test_budget_guard_stops_before_spending(tmp_path):
    store, client, llm = make(tmp_path, budget=0.0004)  # room for one call, not two
    asyncio.run(llm.call(request("a")))
    with pytest.raises(BudgetExceeded):
        asyncio.run(llm.call(request("b")))
    assert len(client.calls) == 1


def test_call_many_deduplicates(tmp_path):
    store, client, llm = make(tmp_path)
    results = asyncio.run(llm.call_many([request("a"), request("a"), request("b")]))
    assert len(results) == 2 and len(client.calls) == 2


def test_batch_runs_at_half_price_and_skips_cached(tmp_path):
    batch_client = FakeBatchClient(lambda params: message({"n": 2}), polls_until_done=2)
    store, client, llm = make(tmp_path, batch_client=batch_client)
    asyncio.run(llm.call(request("a")))
    results = asyncio.run(llm.run_batch([request("a"), request("b"), request("c")], poll_seconds=0))
    assert results[request("a").key].cached
    assert results[request("b").key].data == {"n": 2}
    assert results[request("b").key].cost == pytest.approx(0.0001)
    assert len(batch_client.created) == 1 and store.pending_batches() == {}
    again = asyncio.run(llm.run_batch([request("b"), request("c")], poll_seconds=0))
    assert all(r.cached for r in again.values()) and len(batch_client.created) == 1


def test_batch_is_not_submitted_twice_after_a_crash(tmp_path):
    batch_client = FakeBatchClient(lambda params: message({"n": 3}))
    store, client, llm = make(tmp_path, batch_client=batch_client)
    requests = [request("a"), request("b")]
    items = {r.key[:40]: r.key for r in requests}
    # an earlier process submitted the batch and died before collecting it
    batch_client.add_existing("msgbatch_old", [{"custom_id": cid, "params": {}} for cid in items])
    store.save_batch("msgbatch_old", "test", "development", items)
    results = asyncio.run(llm.run_batch(requests, poll_seconds=0))
    assert batch_client.created == [] and all(r.data == {"n": 3} for r in results.values())
    assert store.pending_batches() == {}


def test_batch_reports_failed_items_and_dry_run_submits_nothing(tmp_path):
    failing = request("b").key[:40]
    batch_client = FakeBatchClient(lambda params: message({"n": 4}), fail_ids=[failing])
    store, client, llm = make(tmp_path, batch_client=batch_client)
    assert asyncio.run(llm.run_batch([request("a"), request("b")], dry_run=True)) == {}
    assert batch_client.created == [] and llm.projected_cost([request("a"), request("b")]) > 0
    results = asyncio.run(llm.run_batch([request("a"), request("b")], poll_seconds=0))
    assert results[request("a").key].ok and not results[request("b").key].ok


def test_failed_calls_are_retried_once_with_more_output_room(tmp_path):
    from pca.llm import RETRY_MAX_TOKENS, Result

    class Flaky(LLM):
        seen = []

        async def call_many(self, requests):
            self.seen.extend(r.max_tokens for r in requests)
            # a call fails while its output limit is small, as a long answer cut off would
            return {r.key: Result(r.key, {"ok": 1} if r.max_tokens >= RETRY_MAX_TOKENS or r.user == "short" else None,
                                  error=None if r.max_tokens >= RETRY_MAX_TOKENS or r.user == "short" else "stopped early")
                    for r in requests}

    llm = Flaky(Store(tmp_path / "c.db"), bucket="test")
    short = Request(model=HAIKU, system="s", user="short", schema={}, purpose="t", max_tokens=16000)
    long = Request(model=HAIKU, system="s", user="long", schema={}, purpose="t", max_tokens=16000)
    results, failed = asyncio.run(llm.run_all([short, long, long], batch=False))
    assert failed == [] and results[short.key].ok and results[long.key].ok  # keyed by the original request
    assert sorted(llm.seen) == [16000, 16000, RETRY_MAX_TOKENS]               # one retry, for the one that failed

    class Broken(Flaky):
        async def call_many(self, requests):
            return {r.key: Result(r.key, None, error="overloaded") for r in requests}

    results, failed = asyncio.run(Broken(Store(tmp_path / "d.db"), bucket="test").run_all([short], batch=False))
    assert failed == [short] and not results[short.key].ok


def test_a_call_cut_off_at_the_largest_output_limit_is_not_retried_unchanged(tmp_path):
    from pca.llm import RETRY_MAX_TOKENS, Result

    class CutOff(LLM):
        seen = []

        async def call_many(self, requests):
            self.seen.extend(r.max_tokens for r in requests)
            return {r.key: Result(r.key, None, error="stopped early: max_tokens") for r in requests}

    llm = CutOff(Store(tmp_path / "d.db"), bucket="test")
    small = Request(model=HAIKU, system="s", user="small", schema={}, purpose="t", max_tokens=16000)
    large = Request(model=HAIKU, system="s", user="large", schema={}, purpose="t", max_tokens=RETRY_MAX_TOKENS)
    results, failed = asyncio.run(llm.run_all([small, large], batch=False))
    # the small one gets one retry with more room; the large one already had it, so it is returned as cut off
    assert sorted(llm.seen) == [16000, RETRY_MAX_TOKENS, RETRY_MAX_TOKENS]
    assert {r.user for r in failed} == {"small", "large"} and results[large.key].cut_off and results[small.key].cut_off

"""Stand-ins for the Anthropic clients, so tests need no API key or network."""
import json
from types import SimpleNamespace


def message(data, input_tokens=1000, output_tokens=200, stop_reason="end_turn", text=None,
            cache_read=0, cache_write=0):
    body = text if text is not None else json.dumps(data)
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=body)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                              cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write),
    )


class FakeAsyncClient:
    """responder(params) -> message. Records every call."""

    def __init__(self, responder):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._responder = responder

    async def _create(self, **params):
        self.calls.append(params)
        return self._responder(params)


class FakeBatchClient:
    """A sync client whose batches end after a set number of status checks."""

    def __init__(self, responder, polls_until_done=1, fail_ids=()):
        self.created, self.retrieved = [], 0
        self._responder, self._polls, self._fail = responder, polls_until_done, set(fail_ids)
        self._batches = {}
        self.messages = SimpleNamespace(batches=SimpleNamespace(
            create=self._create, retrieve=self._retrieve, results=self._results))

    def _create(self, requests):
        batch_id = f"msgbatch_{len(self._batches) + 1}"
        self._batches[batch_id] = {"requests": list(requests), "polls": 0}
        self.created.append(batch_id)
        return SimpleNamespace(id=batch_id, processing_status="in_progress")

    def _retrieve(self, batch_id):
        self.retrieved += 1
        batch = self._batches[batch_id]
        batch["polls"] += 1
        status = "ended" if batch["polls"] >= self._polls else "in_progress"
        return SimpleNamespace(id=batch_id, processing_status=status)

    def _results(self, batch_id):
        for request in self._batches[batch_id]["requests"]:
            if request["custom_id"] in self._fail:
                yield SimpleNamespace(custom_id=request["custom_id"], result=SimpleNamespace(type="errored"))
            else:
                yield SimpleNamespace(custom_id=request["custom_id"], result=SimpleNamespace(
                    type="succeeded", message=self._responder(request["params"])))

    def add_existing(self, batch_id, requests):
        """Simulate a batch submitted by an earlier process."""
        self._batches[batch_id] = {"requests": list(requests), "polls": 0}

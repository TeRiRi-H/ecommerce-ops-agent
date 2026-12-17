import pytest
from app.infrastructure import telemetry as ot, events
from app.services import full
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


def test_async_trace(full_db):
    export = InMemorySpanExporter()
    ot.PROVIDER.add_span_processor(SimpleSpanProcessor(export))
    with ot.span("api.request") as root, full.database() as db:
        eid = events.enqueue(db, "store_001", "confidential-body")
    sent = []
    events.dispatch(sent.append)
    events.consume(eid, sent[0]["consumer"], lambda db, row: None)
    with pytest.raises(ValueError), ot.span("tool", root):
        raise ValueError("private-token")
    output = export.get_finished_spans()
    assert len({s.context.trace_id for s in output}) == 1
    assert len(output) >= 4
    assert all("confidential" not in s.to_json() and "private-token" not in s.to_json() for s in output)
    export.shutdown()

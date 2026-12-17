"""Only fixed operation names and opaque trace IDs cross the telemetry boundary."""

import logging
from collections import deque
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from app.config import get_settings

LOG = logging.getLogger(__name__)
RECENT = deque(maxlen=256)
PROP = TraceContextTextMapPropagator()
PROVIDER = TracerProvider(resource=Resource({"service.name": "xingfan"}))
if endpoint := get_settings().knowledge_otlp:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    PROVIDER.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=2)))
TRACER = PROVIDER.get_tracer("xingfan")


def parent() -> str:
    carrier = {}
    PROP.inject(carrier)
    return carrier.get("traceparent", "")


@contextmanager
def span(name: str, carrier: str | None = None):
    context = PROP.extract({"traceparent": carrier}) if carrier else None
    with TRACER.start_as_current_span(
        name, context=context, record_exception=False, set_status_on_exception=False
    ) as current:
        cid = parent()
        try:
            yield cid
        except BaseException:
            current.set_status(trace.StatusCode.ERROR)
            raise
        finally:
            record = (
                name,
                cid,
                getattr(current, "status", trace.Status(trace.StatusCode.UNSET)).status_code.name,
            )
            RECENT.append(record)
            LOG.info("span %s %s %s", *record)


class TraceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith(
            ("/api/knowledge/", "/api/tasks", "/api/chat/stream")
        ):
            return await self.app(scope, receive, send)
        with span("api.request") as cid:

            async def respond(message):
                if message["type"] == "http.response.start" and cid:
                    message["headers"].append((b"x-trace-id", cid.split("-")[1].encode()))
                await send(message)

            await self.app(scope, receive, respond)

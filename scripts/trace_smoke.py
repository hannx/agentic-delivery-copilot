"""Owner's manual check: send one redacted synthetic trace to Langfuse and print its URL.

Run with ``uv run --env-file .env python scripts/trace_smoke.py``. The trace carries a
pooled name, a company, an email and a fake Langfuse-shaped key; in Langfuse it must show
only ``[PERSON]``, ``[COMPANY]``, ``[EMAIL]`` and ``[SECRET]``. No model is called.
"""

from __future__ import annotations

import sys
import uuid
from collections.abc import Mapping
from decimal import Decimal

from langfuse import Langfuse

from delivery_contracts.name_pools import email_for
from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.bootstrap.tracing import (
    LANGFUSE_PUBLIC_KEY,
    LANGFUSE_SECRET_KEY,
    LangfuseFactory,
    build_tracer,
)
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage


def main(env: Mapping[str, str] | None = None, client_factory: LangfuseFactory = Langfuse) -> int:
    """Send the smoke trace; return 0 on success, 1 if Langfuse is not configured."""
    run_id = f"trace-smoke-{uuid.uuid4().hex[:8]}"
    tracer = build_tracer(run_id, env=env, client_factory=client_factory)
    sink = tracer.sink
    if not isinstance(sink, LangfuseTraceSink):
        sys.stderr.write(
            f"Set {LANGFUSE_PUBLIC_KEY} and {LANGFUSE_SECRET_KEY} (see .env.example)\n"
        )
        return 1
    # A fake key is put into the trace on purpose: the check is that it arrives redacted.
    fake_key = "sk-" + "lf-" + "smoke0000fake"
    tracer.record(
        TraceEvent(
            kind=TraceKind.AGENT_CALL,
            name="trace smoke",
            role="smoke",
            model="none",
            input={"user_prompt": f"Ada Larkspur ({email_for('Ada', 'Larkspur')}) key {fake_key}"},
            output={"text": "Brightmoor Foods asked Larkspur to call back."},
            metadata={"note": "synthetic smoke trace, no model call"},
            usage=Usage(input_tokens=1, output_tokens=1),
            cost_usd=Decimal(0),
        )
    )
    tracer.flush()
    url = sink.trace_url()
    if url is None:
        sys.stderr.write("Langfuse returned no trace URL; check LANGFUSE_HOST and the project\n")
        return 1
    sys.stdout.write(f"{url}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Privacy-minimal event storage implemented with Tortoise ORM."""

from __future__ import annotations

from collections import Counter

from splitlab.models import DemoEvent


async def record_event(event_type: str, outcome: str = "") -> None:
    """Persist an aggregate event without any raw applicant information."""
    await DemoEvent.create(event_type=event_type, outcome=outcome)


async def read_metrics() -> dict[str, int]:
    """Return aggregate event counts using ORM queries only."""
    event_types = await DemoEvent.all().values_list("event_type", flat=True)
    counts = Counter(event_types)
    return {
        "assessments": counts.get("assessment", 0),
        "simulations": counts.get("simulation", 0),
        "total_events": len(event_types),
    }

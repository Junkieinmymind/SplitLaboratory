"""Privacy-minimal event storage implemented with Tortoise ORM."""

from __future__ import annotations

from splitlab.models import DemoEvent


async def record_event(event_type: str, outcome: str = "") -> None:
    """Persist an aggregate event without any raw applicant information."""
    await DemoEvent.create(event_type=event_type, outcome=outcome)


async def read_metrics() -> dict[str, int]:
    """Return aggregate event counts using ORM queries only."""
    assessments = await DemoEvent.filter(event_type="assessment").count()
    simulations = await DemoEvent.filter(event_type="simulation").count()
    total_events = await DemoEvent.all().count()
    return {
        "assessments": assessments,
        "simulations": simulations,
        "total_events": total_events,
    }

"""Tortoise ORM models for the SplitLab demo database."""

from tortoise import fields
from tortoise.models import Model


class DemoEvent(Model):
    """Aggregated demo event; raw financial application data is never stored."""

    id = fields.IntField(primary_key=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    event_type = fields.CharField(max_length=32)
    outcome = fields.CharField(max_length=32, default="")

    class Meta:
        table = "demo_events"
        ordering = ["id"]

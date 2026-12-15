"""Create the first demo admin through an explicit local operator action.

Run with: uv run --locked python scripts/seed_demo_admin.py
There is intentionally no default username or password and no public admin
registration endpoint.
"""

from __future__ import annotations

import asyncio
import getpass
import re
import sys
from uuid import uuid4

from tortoise import Tortoise
from tortoise.exceptions import IntegrityError
from pwdlib import PasswordHash

from splitlab.config import settings
from splitlab.db import build_tortoise_config
from splitlab.models import User


def validate_username(value: str) -> str:
    normalized = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", normalized):
        raise ValueError("Use 3-64 ASCII letters, digits, dot, underscore or hyphen")
    return normalized


async def create_admin(username: str, password: str) -> None:
    await Tortoise.init(config=build_tortoise_config(settings.database_path))
    try:
        await Tortoise.generate_schemas(safe=True)
        existing = await User.filter(username=username).first()
        if existing is not None:
            raise ValueError(
                "That username already exists. This command never promotes an "
                "existing public account to admin."
            )
        await User.create(
            user_id=str(uuid4()),
            username=username,
            password_hash=PasswordHash.recommended().hash(password),
            role="admin",
            is_active=True,
            version=1,
        )
    except IntegrityError as exc:
        raise ValueError("Could not create admin; username may already exist") from exc
    finally:
        await Tortoise.close_connections()


def main() -> int:
    try:
        username = validate_username(input("New admin username: "))
        password = getpass.getpass("New admin password (minimum 12 characters): ")
        confirmation = getpass.getpass("Repeat password: ")
        if len(password) < 12 or len(password) > 128:
            raise ValueError("Password must contain 12-128 characters")
        if password != confirmation:
            raise ValueError("Passwords do not match")
        asyncio.run(create_admin(username, password))
    except (ValueError, EOFError, KeyboardInterrupt) as exc:
        print(f"Admin was not created: {exc}", file=sys.stderr)
        return 1
    print(f"Admin account {username!r} created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

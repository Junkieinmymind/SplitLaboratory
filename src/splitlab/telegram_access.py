"""Explicit Mini App pairing and login. The regular password path stays available."""

import hmac
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from splitlab.auth import _issue_access_token, _unauthorized
from splitlab.models import TelegramLaunch, TelegramLink, User


class Launch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    init_data: str = Field(min_length=1, max_length=8192)


def fingerprint(token, chat_id):
    return hmac.digest(token.encode(), f"splitlab:telegram:{chat_id}".encode(), "sha256").hex()


def verify_launch(token, raw):
    try:
        from aiogram.utils.web_app import safe_parse_webapp_init_data
    except ImportError:
        raise HTTPException(503, "TELEGRAM_DISABLED") from None
    try:
        fields = parse_qsl(raw, strict_parsing=True, keep_blank_values=True)
        if len(dict(fields)) != len(fields):
            raise ValueError
        data = safe_parse_webapp_init_data(token=token, init_data=raw)
        age = (datetime.now(UTC) - data.auth_date).total_seconds()
        if not data.user or data.user.is_bot or not -30 <= age <= 300:
            raise ValueError
        return fingerprint(token, data.user.id), dict(fields)["hash"]
    except (ValueError, KeyError, TypeError, OverflowError):
        raise HTTPException(400, "TELEGRAM_INVALID") from None


def telegram_router(token, secret, ttl, current_user):
    router = APIRouter(prefix="/api/v1", tags=["Telegram"])

    async def consume(payload, owner=None):
        identity, signature = verify_launch(token, payload.init_data)
        try:
            async with in_transaction() as db:
                await TelegramLaunch.filter(
                    used_at__lt=datetime.now(UTC) - timedelta(minutes=10)
                ).using_db(db).delete()
                await TelegramLaunch.create(signature=signature, using_db=db)
                if owner is not None:
                    if owner.role != "user":
                        raise HTTPException(403, "forbidden")
                    await TelegramLink.create(identity=identity, user_id=owner.user_id, using_db=db)
                    return owner
                link = await TelegramLink.filter(identity=identity).using_db(db).first()
                if not link:
                    raise HTTPException(400, "TELEGRAM_NOT_LINKED")
                user = await User.filter(user_id=link.user_id, is_active=True, role="user").using_db(db).first()
                if not user:
                    raise _unauthorized()
                return user
        except IntegrityError:
            raise HTTPException(409, "TELEGRAM_CONFLICT") from None

    @router.get("/users/me/telegram")
    async def status(user: User = Depends(current_user)):
        return {"linked": await TelegramLink.filter(user_id=user.user_id).exists()}

    @router.post("/users/me/telegram")
    async def link(payload: Launch, user: User = Depends(current_user)):
        await consume(payload, user)
        return {"linked": True}

    @router.delete("/users/me/telegram")
    async def unlink(user: User = Depends(current_user)):
        await TelegramLink.filter(user_id=user.user_id).delete()
        return {"linked": False}

    @router.post("/auth/telegram")
    async def login(payload: Launch):
        user = await consume(payload)
        return {"access_token": _issue_access_token(user.user_id, secret, ttl),
                "token_type": "bearer", "expires_in": ttl * 60}

    return router

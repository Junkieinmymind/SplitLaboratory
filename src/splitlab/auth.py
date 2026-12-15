"""C1 authentication: Argon2 passwords, short-lived JWT and DB-backed roles."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from pwdlib import PasswordHash

from splitlab.models import AuditLog, DemoProfile, User, Wallet
from splitlab.money import format_money, parse_money
from splitlab.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    DisableUserRequest,
    TokenResponse,
    UpdateMeRequest,
    UserListResponse,
    UserResponse,
)

JWT_ISSUER = "splitlab"
JWT_ALGORITHM = "HS256"
PASSWORD_HASHER = PasswordHash.recommended()
# A fixed dummy Argon2 hash keeps unknown usernames on the same expensive path.
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(
    "splitlab-dummy-password-that-is-never-valid"
)
BEARER = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def _user_payload(user: User) -> dict[str, object]:
    """Return the public user fields; never expose password_hash."""
    return {
        "user_id": user.user_id,
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
        "version": user.version,
    }


def _issue_access_token(user_id: str, secret: str, ttl_minutes: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": user_id,
            "iss": JWT_ISSUER,
            "iat": now,
            "exp": now + timedelta(minutes=ttl_minutes),
            "jti": str(uuid4()),
        },
        secret,
        algorithm=JWT_ALGORITHM,
    )


def _auth_not_configured() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="auth_not_configured",
    )


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="invalid_credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def create_auth_router(
    secret_key: str | None,
    token_ttl_minutes: int = 60,
):
    """Create C1 routes and reusable DB-backed identity dependencies.

    No default JWT key is ever used. Missing/short keys leave the auth endpoints
    disabled in local development and are rejected at app creation in public
    or production environments.
    """
    router = APIRouter(prefix="/api/v1", tags=["authentication"])
    auth_enabled = bool(secret_key and len(secret_key) >= 32)

    async def get_current_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(BEARER),
    ) -> User:
        if not auth_enabled or secret_key is None:
            raise _auth_not_configured()
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise _unauthorized()

        try:
            claims = jwt.decode(
                credentials.credentials,
                secret_key,
                algorithms=[JWT_ALGORITHM],
                issuer=JWT_ISSUER,
                options={
                    "require": ["sub", "iss", "iat", "exp", "jti"],
                    "verify_aud": False,
                },
            )
        except InvalidTokenError as exc:
            raise _unauthorized() from exc

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise _unauthorized()

        user = await User.filter(user_id=subject).first()
        if user is None or not user.is_active:
            raise _unauthorized()
        # Role is intentionally read from SQLite on every request. A JWT claim
        # can never preserve admin access after an operator disables/demotes it.
        return user

    async def require_admin(user: User = Depends(get_current_user)) -> User:
        if user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="forbidden",
            )
        return user

    @router.post(
        "/auth/register",
        response_model=UserResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def register(payload: AuthRegisterRequest) -> dict[str, object]:
        if not auth_enabled:
            raise _auth_not_configured()

        password_hash = await run_in_threadpool(
            PASSWORD_HASHER.hash, payload.password
        )
        user_id = str(uuid4())
        try:
            async with in_transaction() as connection:
                user = await User.create(
                    user_id=user_id,
                    username=payload.username,
                    password_hash=password_hash,
                    role="user",
                    display_name=payload.display_name,
                    is_active=True,
                    version=1,
                    using_db=connection,
                )
                # An empty virtual wallet is created with the account. No seed
                # grant or money is created implicitly at registration.
                await Wallet.create(
                    wallet_id=str(uuid4()),
                    user_id=user.user_id,
                    balance_minor=0,
                    using_db=connection,
                )
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="username_exists",
            ) from exc
        return _user_payload(user)

    @router.post("/auth/login", response_model=TokenResponse)
    async def login(payload: AuthLoginRequest) -> dict[str, object]:
        if not auth_enabled or secret_key is None:
            raise _auth_not_configured()

        user = await User.filter(username=payload.username).first()
        encoded_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        try:
            verified = await run_in_threadpool(
                PASSWORD_HASHER.verify, payload.password, encoded_hash
            )
        except Exception:
            verified = False

        if user is None or not verified or not user.is_active:
            raise _unauthorized()

        token = _issue_access_token(
            user.user_id,
            secret_key,
            token_ttl_minutes,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": token_ttl_minutes * 60,
        }

    @router.get("/auth/me", response_model=UserResponse)
    async def auth_me(user: User = Depends(get_current_user)) -> dict[str, object]:
        return _user_payload(user)

    @router.get("/users/me/profile")
    async def read_my_profile(response: Response, current: User = Depends(get_current_user)):
        """Only the account owner can retrieve the synthetic profile."""
        response.headers["Cache-Control"] = "no-store"
        async with in_transaction() as connection:
            user = await User.filter(user_id=current.user_id, is_active=True).using_db(connection).first()
            if user is None:
                raise _unauthorized()
            saved = await DemoProfile.filter(user_id=user.user_id).using_db(connection).first()
            return {
                "display_name": user.display_name,
                "version": user.version,
                "profile_storage_consent": saved is not None,
                "profile": None if saved is None else {
                    "income": format_money(saved.monthly_income_minor),
                    "monthly_expenses": format_money(saved.monthly_expenses_minor),
                    "existing_obligations": format_money(saved.monthly_obligations_minor),
                },
            }

    @router.patch("/users/me", response_model=UserResponse)
    async def update_me(
        payload: UpdateMeRequest,
        current: User = Depends(get_current_user),
    ) -> dict[str, object]:
        async with in_transaction() as connection:
            user = (
                await User.filter(user_id=current.user_id)
                .using_db(connection)
                .select_for_update()
                .first()
            )
            if user is None or not user.is_active:
                raise _unauthorized()
            if payload.version != user.version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="VERSION_CONFLICT",
                )
            if "display_name" in payload.model_fields_set:
                user.display_name = payload.display_name

            if payload.profile_storage_consent is True:
                assert payload.profile is not None
                profile_values = {
                    "income_minor": parse_money(payload.profile.income),
                    "expenses_minor": parse_money(payload.profile.monthly_expenses),
                    "obligations_minor": parse_money(payload.profile.existing_obligations),
                }

                profile = (
                    await DemoProfile.filter(user_id=user.user_id)
                    .using_db(connection)
                    .first()
                )
                now = datetime.now(UTC)
                if profile is None:
                    await DemoProfile.create(
                        profile_id=str(uuid4()),
                        user_id=user.user_id,
                        monthly_income_minor=profile_values["income_minor"],
                        monthly_expenses_minor=profile_values["expenses_minor"],
                        monthly_obligations_minor=profile_values["obligations_minor"],
                        consent_granted_at=now,
                        using_db=connection,
                    )
                else:
                    profile.monthly_income_minor = profile_values["income_minor"]
                    profile.monthly_expenses_minor = profile_values["expenses_minor"]
                    profile.monthly_obligations_minor = profile_values["obligations_minor"]
                    profile.consent_granted_at = now
                    profile.version += 1
                    profile.updated_at = now
                    await profile.save(using_db=connection)
                await AuditLog.create(
                    audit_id=str(uuid4()),
                    actor_id=user.user_id,
                    action="profile.consent.granted",
                    entity_type="demo_profile",
                    entity_id=user.user_id,
                    details={"profile_storage_consent": True},
                    using_db=connection,
                )
            elif payload.profile_storage_consent is False:
                profile = (
                    await DemoProfile.filter(user_id=user.user_id)
                    .using_db(connection)
                    .first()
                )
                if profile is not None:
                    await profile.delete(using_db=connection)
                    await AuditLog.create(
                        audit_id=str(uuid4()),
                        actor_id=user.user_id,
                        action="profile.consent.revoked",
                        entity_type="demo_profile",
                        entity_id=user.user_id,
                        details={"profile_storage_consent": False, "profile_deleted": True},
                        using_db=connection,
                    )

            user.version += 1
            user.updated_at = datetime.now(UTC)
            await user.save(
                using_db=connection,
                update_fields=["display_name", "version", "updated_at"],
            )
        return _user_payload(user)

    @router.get("/admin/users", response_model=UserListResponse)
    async def list_users(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        _: User = Depends(require_admin),
    ) -> dict[str, object]:
        query = User.all()
        total = await query.count()
        items = await (
            query.order_by("created_at", "user_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [_user_payload(item) for item in items],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.patch(
        "/admin/users/{user_id}",
        response_model=UserResponse,
    )
    async def disable_user(
        user_id: str,
        payload: DisableUserRequest,
        actor: User = Depends(require_admin),
    ) -> dict[str, object]:
        async with in_transaction() as connection:
            target = (
                await User.filter(user_id=user_id)
                .using_db(connection)
                .select_for_update()
                .first()
            )
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="not_found",
                )
            if payload.version != target.version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="VERSION_CONFLICT",
                )
            if target.user_id == actor.user_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="cannot_disable_self",
                )

            if target.is_active:
                target.is_active = False
                target.version += 1
                target.updated_at = datetime.now(UTC)
                await target.save(
                    using_db=connection,
                    update_fields=["is_active", "version", "updated_at"],
                )
                await AuditLog.create(
                    audit_id=str(uuid4()),
                    actor_id=actor.user_id,
                    action="user.disable",
                    entity_type="user",
                    entity_id=target.user_id,
                    details={
                        "old_is_active": True,
                        "new_is_active": False,
                        "new_version": target.version,
                    },
                    using_db=connection,
                )
        return _user_payload(target)

    return router, get_current_user, require_admin


__all__ = [
    "create_auth_router",
]

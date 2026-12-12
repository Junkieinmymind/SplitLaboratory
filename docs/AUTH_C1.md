# C1 Authentication implementation

The main branch now includes the approved minimum account/security layer via PR #25:

- Public registration always creates role user; request bodies reject extra
  fields, so clients cannot supply or override a role.
- Passwords are hashed with Argon2 through pwdlib. Passwords and hashes are
  never included in API responses.
- JWT access tokens use a fixed HS256 algorithm, issuer and required claims.
  The token contains an immutable user subject; roles are deliberately not
  trusted from token claims.
- Each protected request reloads the account and current role from SQLite.
  Disabling an account therefore revokes existing access tokens immediately.
- GET /api/v1/auth/me, optimistic-version PATCH /api/v1/users/me,
  admin-only user listing and versioned account disable are implemented.
- Admin account disable writes an append-only audit_log record in the same
  database transaction. An admin cannot disable their own account.
- Registration creates one empty virtual wallet in the same transaction.
  It does not create any funds.
- The first admin must be created explicitly by an operator using
  uv run --locked python scripts/seed_demo_admin.py. The command prompts for
  the password and does not promote an existing public account.

## Secret handling

Set AUTH_JWT_SECRET to a random secret with at least 32 characters, e.g.
generate one with python -c "import secrets; print(secrets.token_urlsafe(48))".
Do not commit it. The application does not contain a default secret. In local
development, missing/short configuration leaves C1 endpoints disabled with
HTTP 503. With SPLITLAB_ENV=production (or prod/public), the app refuses to
start without a valid secret. Token lifetime is configured with
AUTH_TOKEN_TTL_MINUTES (5-1440; default 60).

## Remaining

- The /api/v1 domain routes for wallets/orders/installments/payments and
  reminders have not been exposed yet; they must depend on these DB-backed
  identity functions rather than caller-supplied user IDs.
- The API currently supports display-name update only. Synthetic profile
  persistence opt-in is a separate C2 operation and is not implied by account
  creation.
- Admin role creation is an operator-only seed process, not a public route.
- Password reset, email verification, refresh tokens and external identity
  providers are not part of this demo C1 scope.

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
Never commit it. The development launcher generates a temporary random key when none is set. Direct ASGI startup without a key disables local auth. Public mode and the combined Telegram launcher require a persistent key. Token lifetime is 5–1440 minutes, default 60.

The authenticated v1 API includes wallet, order, payment and reminder routes. Profile editing and opt-in are separate from registration. The Telegram account can be paired after password login. Unlinking stops future Telegram login. Admin accounts remain operator-managed.

# BNPL backend — implementation status

## Persistence and domain services

SQLite + Tortoise ORM stores:

- users, consented synthetic demo_profiles, products;
- underwriting applications and append-only decision snapshots;
- orders, four-week payment plans and installments;
- virtual wallets, append-only wallet_transactions and payment facts;
- reminder drafts and append-only audit metadata.

All new financial values are stored as integer kopecks. SQLite uses WAL,
foreign-key enforcement and a busy timeout. A versioned migration workflow
is still required before evolving an already deployed non-empty database.

## Authenticated API v1

The v1 router uses the C1 dependency from Auth. Identity, active status and role
are reloaded from SQLite on protected requests; request bodies never supply a
trusted user_id. Foreign-owned objects return 404.

Implemented routes:

- Auth: register, login, me, profile and admin account controls.
- Wallet: GET own balance, own transaction history, idempotent demo top-up.
- Catalog: list/detail with filters; admin create/update with audit and version.
- Underwriting: limit quote, application creation, own application list/detail.
- Purchases: own orders and plans; installments list; manual virtual payment;
  own payments history.
- Reminders: own reminder list/detail.
- Admin: read-only risk rules.

C1 account authentication was merged in PR #25. PR #27 adds the BNPL domain API
and the additional C2/C5 behavior; branch CI passed 78 pytest tests, Ruff,
wheel packaging, Docker build/healthcheck/API smoke and SQLite restart smoke.

## Money boundary and Risk Engine

The public v1 API accepts money as canonical strings with two decimal places
(e.g. "90000.50"); floats and JSON number values are rejected. The database and
Python domain layer use integer kopecks. The v1 calculate_limit_minor function
implements the approved formula in minor units:

- D = max(I - E - O, 0)
- L0 = min(0.30 * D, 3,000,000 minor)
- L = floor((L0 * k) / 10,000) * 10,000 minor
- k = 1.00 on_time, 0.75 no_history, 0.40 late
- minimum limit = 100,000 minor

The old calculate_limit and legacy /api/assess route remain unchanged in whole
RUB for compatibility and the frozen risk benchmark. LLM only explains the
calculated result; it does not calculate or change the limit.

## C2 and C5

Synthetic I/E/O values are stored only after explicit profile_storage_consent.
Revoking consent deletes demo_profiles; audit_log records the consent action
without storing the financial values. Without opt-in, values are used only for
the current request.

C5 checks only an installment already marked overdue by a trusted backend
process. An active overdue installment causes a new application to be stored
as rejected with OVERDUE_ACTIVE and prevents order/payment-plan creation. A
past due_date alone never changes installment status.

## Deliberate limitations

- The web UI still uses legacy /api/* routes; frontend migration to v1 is
  separate work. The APIs can be exercised via /docs or authenticated clients.
- Reminder endpoints read pending drafts. There is no scheduler, background
  dispatch or real Telegram delivery yet.
- No virtual clock, automatic debit, fees, payment provider, bank integration,
  real money or real lending.
- The current service uses additive Tortoise schema generation. Versioned
  migrations and safe upgrade tests remain required.

# BNPL backend — implementation status

## Persistence and domain services

SQLite + Tortoise ORM stores:

- users, consented synthetic demo_profiles, products;
- underwriting applications and decision snapshots subject to application deletion rules;
- orders, four-installment payment plans and installments;
- virtual wallets, append-only wallet_transactions and payment facts;
- reminder drafts and append-only audit metadata.

All new financial values are stored as integer kopecks. SQLite uses WAL,
foreign-key enforcement and a busy timeout. A versioned migration workflow
is still required before evolving an already deployed non-empty database.

## Authenticated API v1

The v1 router uses the C1 dependency from Auth. Identity, active status and role
are reloaded from SQLite on protected requests; request bodies never supply a
trusted user_id. Foreign-owned objects return 404.

Implemented routes as of 19 December 2026 ([API table](../README.md#api))

- Auth: register, login, me, profile and admin account controls.
- Wallet: GET own balance, own transaction history, idempotent demo top-up.
- Catalog includes shared items, private custom products and versioned admin edits.
- Underwriting: limit quote, application creation, own application list/detail and deletion before payment or delinquency.
- Purchases: own orders and plans; installments list; manual virtual payment;
  own payments history and editable intervals of 1–365 days.
- Reminders: own reminder list/detail.
- Personal clock with version checks for advance and reset.
- Admin access to risk rules and seven-day analytics.

See the [QA report](QA_E2E_REPORT.md) for the latest release checks and their scope.

## Money boundary and Risk Engine

The public v1 API accepts money as canonical strings with two decimal places
(e.g. "90000.50"); floats and JSON number values are rejected. The database and
Python domain layer use integer kopecks. The v1 calculate_limit_minor function
implements the approved formula in minor units:

- D = max(I - E - O, 0)
- L0 = min(floor(0.30 * D), 3,000,000 minor)
- L = floor((L0 * k) / 10,000) * 10,000 minor
- k = 1.00 on_time, 0.75 no_history, 0.40 late
- reject if L is below 100,000 minor units

The old calculate_limit and legacy /api/assess route remain unchanged in whole
RUB for compatibility and the frozen risk benchmark. LLM only explains the
calculated result; it does not calculate or change the limit.

## C2 and C5

Synthetic I/E/O values are stored only after explicit profile_storage_consent.
Revoking consent deletes demo_profiles; audit_log records the consent action
without storing the financial values. Without opt-in, values are used only for
the current request.

C5 blocks new purchases while an overdue installment exists. The server reconciles dates and active orders in timeline.py. Payment on the due date is on time. After a delayed payment the history multiplier changes. No late fee is charged.

## Runtime

The web client uses API v1. The default window for upcoming in-app reminders is two days. Private Telegram notifications are opt-in and require combined mode. The payment summary aggregates the full account independently of pagination. No automatic debit, real transfers or lending. Personal clocks are available in the workspace. See [the clock contract](PERSONAL_CLOCK.md). Existing SQLite tables still require a migration plan before changing their columns.

# Backend wallet and ledger foundation

This branch introduces the first persistence layer for the approved BNPL domain
contract. It is intentionally additive: the existing demo_events model and
legacy API remain unchanged.

## Included

- Tortoise models for local demo users, consented synthetic profiles, products,
  underwriting application/decision records, orders, payment plans, installments,
  virtual wallets, append-only wallet transactions and payment facts.
- SQLite WAL, foreign-key enforcement and a 5-second busy timeout.
- Integer minor units (kopecks) for all new financial records.
- Atomic domain operations for wallet creation, virtual top-up, order/plan
  creation from an approved application and installment repayment.
- Idempotency keys on wallet ledger entries and payment facts.
- Owner checks in service methods; missing/foreign-owned records return the same
  not-found domain error.
- Rollback-safe insufficient-funds checks and exact four-part payment schedules.
- Integration tests covering order creation, balance/ledger reconciliation,
  idempotency, ownership, insufficient funds and plan completion.
- Reminder persistence rechecks owner, installment status, amount and due date;
  unique `(installment_id, kind, channel)` provides idempotent storage.

## Deliberately not exposed yet

The C1 auth layer is implemented in the adjacent auth stage (PR #25): JWT
identity, Argon2 hashing, DB-backed roles, registration/login, owner identity,
admin listing/disable and transactional audit logging. The wallet/order/payment
services still do not have public /api/v1 routes; those must depend on the auth
identity rather than caller-supplied user IDs.

The current Risk Engine still accepts whole RUB, while the target persistence
contract uses kopecks. This branch does not silently convert or alter the
risk formula. Underwriting application/decision persistence is modeled, but
the coordinated money-utility and API-boundary migration must happen before
the new assessment API is wired to it.

Likewise, overdue status remains a trusted backend fact. This branch can pay an
installment already marked overdue as paid_late, but it does not invent a
virtual clock, automatic overdue ticker, late fees or recurring Telegram
delivery.

The app currently creates additive tables using Tortoise schema generation.
A versioned migration workflow is still needed before evolving an already
deployed non-empty database schema.


## Reminder persistence

The deterministic Reminder Agent core was merged in PR #20. The persistence
stage adds the `reminders` table and `persist_reminder()` in
`src/splitlab/reminders.py`.

A draft is stored only when its user owns the order/plan and the current
installment status, amount and due date still match the facts used to generate
the reminder. The database uniqueness key is
`(installment_id, kind, channel)`: retries return the existing record, while
in-app and Telegram channels remain independent. Cancellation at the order
level prevents creation. Persistence only creates a `pending` record; it does
not mark reminders sent, send Telegram messages, run a scheduler or change
installment status.

Public reminder endpoints, frontend integration and delivery remain future work.
C1 account authentication is now implemented in PR #25; domain API route integration
is the next step.

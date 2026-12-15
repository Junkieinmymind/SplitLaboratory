# QA E2E report — 13 December 2026

**Merged in PR #29:** e572a05950a7de352b71d8276d105b0cc714adbb.

> Historical report for #29. Browser coverage was added in #42. See the [current project board](PROJECT_BOARD.md) and [test commands](ROADMAP.md).

## Runtime/API coverage

- Auth: register/login, guest 401, bearer-protected user endpoints.
- Catalog and underwriting: list products, get limit quote, submit application, check approved decision and server-generated four-installment plan.
- Wallet/ledger: zero initial balance, top-up, idempotent repeated top-up, payment of a persisted installment, resulting balance and transaction ledger.
- Orders/history: owner can list/open own order; foreign owner gets 404.
- C5: backend-set overdue status rejects a new application with OVERDUE_ACTIVE; there is no public client endpoint to self-mark an installment overdue.
- C2: transient profile with consent false is not persisted.
- Reminders: owner-scoped read endpoint returns an empty list for the synthetic flow; no generation/sending is claimed.

## Persistence after process restart

A TestClient test opens the same SQLite file in a second FastAPI lifespan and confirms persisted wallet balance, order, four installments, payment record and ledger. It retries the original top-up/payment idempotency keys and confirms no duplicate debit/credit.

The Docker smoke does the same against a running container: it executes a real HTTP BNPL path, stops/removes the container, starts a new container with the same named SQLite volume, logs in again and verifies the wallet, order, installments, payments and ledger. The workflow supplies only a fixed test JWT secret, not production credentials.

## Final CI evidence

- Push run: [49134495956](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134495956) — success.
- Pull-request run: [49134700367](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134700367) — success.
- Results: **81 pytest passed, 1 warning**; Ruff, Node syntax, uv lock/install, wheel and packaged catalogue, Docker build/health/HTTP smoke/restart persistence all passed.

## Explicitly out of scope

No live GigaChat, Telegram, payments provider, scheduler, automatic debit, real money movement or browser automation. The reminder endpoint is read-only. Browser E2E with Chromium/Playwright and versioned ORM migrations remain follow-up work.

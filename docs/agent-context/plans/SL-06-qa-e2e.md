# План SL-06 — QA / DevOps: сквозные тесты и Docker smoke

- Человек-владелец: @kraxmal123097
- AI-профиль: .github/agents/qa-devops-engineer.agent.md
- GitHub Issue: https://github.com/Junkieinmymind/SplitLaboratory/issues/6
- Статус: **закрыт 13.12.2026** после PR #29 (merge commit e572a05950a7de352b71d8276d105b0cc714adbb). Авторский PR #16 участника сохранён открытым и не переписан.

## Что проверяется сейчас

1. Legacy smoke: DB-aware health, пять товаров, assessment, четырёхчастная simulation и metrics.
2. Authenticated API E2E: registration/login, wallet, top-up, catalog, limit quote, underwriting application, approved order, четыре installments, repayment, payments, ledger и reminder read endpoint.
3. Идемпотентность: повторный top-up/payment с тем же ключом не создаёт вторую операцию.
4. Ownership: чужой order ID возвращает 404; guest без bearer token получает 401.
5. C5: активная просрочка, заданная доверенным backend-переходом, блокирует новую заявку; клиент не может самостоятельно выставлять overdue.
6. C2: transient profile с profile_storage_consent=false не сохраняется.
7. Restart persistence: новый FastAPI lifespan/ORM connection повторно читает balance/order/installments/payment/ledger; те же idempotency keys безопасны после рестарта.
8. Docker black-box: чистый image build, database-aware HEALTHCHECK, аутентифицированный BNPL flow и restart контейнера с тем же named SQLite volume.
9. Packaging/quality: Python 3.12 uv lock check, locked install, Node syntax check для frontend JS, Ruff, pytest, wheel и package asset check.

## Проверки final PR head

- PR: https://github.com/Junkieinmymind/SplitLaboratory/pull/29
- Push CI: https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134495956
- PR CI: https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134700367
- pytest: 81 passed, 1 warning.
- Ruff, node --check, uv lock/install, wheel build и проверка packaged product catalogue: passed.
- Docker build, healthcheck, legacy smoke, authenticated BNPL API smoke и SQLite volume restart verification: passed.

## Ограничения

- В тестах используются только синтетические данные и test-only JWT secret из GitHub Actions.
- Live GigaChat/Telegram credentials и сетевые отправки не используются.
- Reminder endpoint проверяется как owner-scoped read API. Отсутствие drafts ожидаемо; public generation trigger, scheduler и доставка не изображаются как реализованные.
- Browser E2E через Chromium/Playwright пока не добавлен; UI проверяется статическими contract tests и JS syntax validation.
- Versioned ORM migration workflow остаётся отдельным техническим риском в Issue #2.

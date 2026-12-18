# План SL-05 — Frontend: баланс, график и уведомления

- Текущий ответственный за поддержку веба после закрытия #5: @susejjj
- AI-профиль: .github/agents/frontend.agent.md
- GitHub Issue: https://github.com/Junkieinmymind/SplitLaboratory/issues/5
- Статус: backend endpoints auth, wallet, catalog, underwriting, orders, installments, payments и reminder reads объединены в main через PR #21/#23/#25/#27. UI-интеграция реализована и объединена в main через PR #28 (merge commit 151b10e812d80f25a04f96f32724620a182f6e00); push и PR CI прошли.

## Цель

Показать пользователю учебный баланс, выбранную покупку, четыре платежа, журнал операций и нейтральное напоминание о сроке/просрочке.

## Реализация в текущей ветке

1. Развивать текущий static HTML/CSS/JS frontend; React/Vite и Nginx не внедряются в рамках Issue #5.
2. Использовать фактические runtime endpoints из src/splitlab/auth.py, src/splitlab/bnpl_api.py и DTO из src/splitlab/schemas.py.
3. Реализовать регистрацию/вход, просмотр виртуального кошелька, идемпотентное пополнение, каталог, transient synthetic profile, заявку/решение, историю покупок, график, ручное учебное погашение, историю операций и чтение сохранённых reminder drafts.
4. Реализовать loading/empty/success/validation/server/unauthorized/forbidden states.
5. Не хранить финансовый профиль и другие финансовые значения в localStorage/sessionStorage/cookies/URL. Токен живёт в памяти вкладки и в sessionStorage текущей вкладки, чтобы перезагрузка и переход по логотипу не завершали сеанс; при выходе, закрытии вкладки или ответе 401 он удаляется. Профиль передаётся с profile_storage_consent=false и не сохраняется сервером.
6. Напоминания только читаются из backend. Не имитировать их генерацию, scheduler, доставку Telegram или реальные уведомления.
7. Добавить smoke проверки статических frontend assets и их соответствия API-контракту.

## Ограничения

- Не хранить суммы/доходы/обязательства в браузерных хранилищах, cookies или URL.
- Не дублировать риск-формулу на клиенте.
- Не имитировать реальные списания или отправку платежей.
- Backend возвращает денежные значения в строковом формате с двумя знаками после запятой.
- Для локального запуска auth требует AUTH_JWT_SECRET не менее 32 символов в .env; небезопасный дефолтный секрет не задаётся.

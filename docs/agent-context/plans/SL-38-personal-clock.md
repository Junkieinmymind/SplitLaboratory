# Передача Backend #38

База и цель — feature/personal-clock. Пакет подготовлен вне репозитория.

1. Backend проверяет PersonalClock, GET и POST, business_now, атомарность сверки
   и неизменность системных меток. На отдельной копии v1 проверить --with-clock.
2. Запустить tests/test_personal_clock.py, tests/test_clock_migration.py,
   tests/test_migrate.py, tests/test_migration_api.py, tests/test_bnpl_api.py,
   tests/test_timeline.py и полный набор. Проверить совпадение SQL с Tortoise.
3. Сверить [контракт](../../PERSONAL_CLOCK.md) с Frontend #39. QA #40
   проверяет календарные границы и изоляцию независимо. Ревью @kraxmal123097.
   До трёх приёмок оставить #41 открытым. При интеграции #4 сохранить
   конфигурируемое окно и чтение персональной даты в timeline.py.

# M1: свойства и первичные результаты

Проверенная реализация: [c6d3934](https://github.com/Yakomissarova/NextMic/commit/c6d39349492118c7d982b61a36895ec69ee547d7).
Все 72 теста и 7 задач CI прошли в [реальном запуске](https://github.com/Yakomissarova/NextMic/actions/runs/47940310508).
Изменения представлены в [PR №4](https://github.com/Yakomissarova/NextMic/pull/4).
Ищите артефакты `tests-...`, `sast-...`, `container-...` и их `run-info-*.json`:
в них checked commit, исходный head PR, версии средств и SHA256 машинных отчётов.
Настроенный workflow сам по себе не считается успешной проверкой.

| Свойство и связь | Механизм | Проверка |
| --- | --- | --- |
| Установление пользователя: T-01, SR-01 в границе M1, D-01 | Случайный токен, SHA-256 в БД, общая dependency | Создание профиля, проверка сохранённого хеша; каждый GET/POST/DELETE без токена и с неверными credentials; хеш вместо токена; снимки БД |
| Изоляция списков: T-02, SR-02, часть D-02 | Владелец из CurrentUser; WHERE по owner_id, удаление одновременно по id и owner_id | A/B видят свои списки; чужое удаление 404 без изменений; удаление владельцем 204; подмена JSON-полей 422 |
| Проверка ввода и сохранение состояния | Строгая схема, strip/1–200, FK и ограничения миграции | Границы 1/200/201, Unicode, пустые/нестроковые значения, NUL; реальные ограничения PostgreSQL; ошибка после INSERT и rollback |
| Статический анализ реализации M1 | Bandit из uv.lock, область `app/`, полный JSON | Job SAST; `bandit-version.txt`, `bandit.json`, `run-info-sast.json`; фактические сигналы требуют интерпретации |

Первичные тесты находятся в [test_m1.py](../tests/integration/test_m1.py)
и [test_m1_schemas.py](../tests/test_m1_schemas.py). Учебное подтверждение уже обеспеченного
свойства не требует специально добавленной уязвимости. Проверка «0 находок Bandit» относится
только к его правилам и не заменяет негативные тесты доступа.

## Как воспроизвести

Используйте отдельную `nextmic_test`, указанную в [README](../README.md).
Нельзя направлять проверки миграций/downgrade на базу с важными данными.

```bash
NEXTMIC_DB_NAME=nextmic_test uv run alembic upgrade head
NEXTMIC_TEST_DATABASE_URL=postgresql+psycopg://nextmic:nextmic-local-only@127.0.0.1:5432/nextmic_test uv run pytest -m integration --junitxml=reports/integration.xml
uv run pytest -m "not integration" --junitxml=reports/unit.xml
uv run bandit -r app -f json -o reports/bandit.json
```

В CI миграции дополнительно проходят upgrade → downgrade → upgrade и `alembic check`.
Тесты используют настоящую мигрированную PostgreSQL-схему; SAVEPOINT и внешний rollback
изолируют данные каждого теста. SQLite и фиктивная замена проверки токена не используются.
Инъекция ошибки БД в отдельных тестах явно задана и не является заявлением о реальной аварии.

Личный вклад/понимание M1 и человеческая проверка фиксируются после самостоятельного разбора.
Не переносите технические запуски агента в графу «выполнила самостоятельно».

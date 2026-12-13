# NextMic

Сервер управления очередью закрытой караоке-сессии. Общая техническая основа:
Python 3.12, FastAPI, PostgreSQL 17, SQLAlchemy 2, Alembic, Docker Compose.
Реализована часть M1: профили с токеном и изолированные личные списки песен.
Сессии и очередь остаются следующими этапами. [Контракт M1](docs/m1-contract.md),
[короткая защита](docs/m1-defense.md), [свидетельства](docs/m1-evidence.md).

## Запуск в Docker

Нужны Git и работающий Docker с Compose v2. Из корня клона:

```bash
cp .env.example .env
docker compose up --build --wait --wait-timeout 180
```

В PowerShell вместо `cp` можно использовать `Copy-Item .env.example .env`.
Если `.env` уже есть, сохраните его настройки. Учебные значения из примера не являются
production-секретами; стенд публикует порты только на localhost.

- API: <http://127.0.0.1:8000/docs>.
- `GET /health` → `200 {"status":"ok"}`: процесс работает.
- `GET /ready` → `200 {"status":"ready"}`: API подключается к PostgreSQL.
- Миграции автоматически выполняются отдельным сервисом перед API.
- Остановка: `docker compose down`. Данные сохраняются в Docker volume.
- `docker compose down --volumes` удаляет данные стенда; используйте только для осознанного сброса.

Если запуск не удался: `docker compose ps --all` и `docker compose logs api migrate db`.
Порты 8000 и 5432 должны быть свободны. Если меняете имя/пользователя/пароль БД после
первой инициализации volume, PostgreSQL не применит их автоматически: используйте прежние
значения или отдельно согласуйте пересоздание учебной базы.

## Разработка на компьютере

Установите [uv](https://docs.astral.sh/uv/getting-started/installation/).
Он установит Python 3.12 и зависимости из `uv.lock` в `.venv`.
Системный Python менять не нужно.

```bash
uv sync --locked
docker compose up -d --wait db
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Этот режим использует только контейнер БД. Если ранее запущен весь стенд, сначала
остановите API и миграционный сервис: `docker compose stop api migrate`.
Виртуальное окружение вручную активировать не требуется.

Альтернатива с уже установленным Python 3.12: создать `.venv`, активировать его,
выполнить `python -m pip install --require-hashes -r requirements-dev.txt`, затем команды
`python -m alembic ...`, `python -m uvicorn ...`, `python -m pytest ...`.
Зависимости меняются через uv, а не ручной правкой requirements.

## Проверки

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not integration"
```

Интеграционные тесты запускайте только на **отдельной тестовой PostgreSQL-базе**, не на
личной рабочей базе. Например, при стандартных локальных настройках:

```bash
docker compose exec db createdb -U nextmic nextmic_test
NEXTMIC_DB_NAME=nextmic_test uv run alembic upgrade head
NEXTMIC_TEST_DATABASE_URL=postgresql+psycopg://nextmic:nextmic-local-only@127.0.0.1:5432/nextmic_test uv run pytest -m integration
```

Команда `createdb` нужна один раз; повторный вызов для существующей БД вернёт ошибку.
В PowerShell переменные задаются отдельными командами `$env:NEXTMIC_DB_NAME = 'nextmic_test'`
и `$env:NEXTMIC_TEST_DATABASE_URL = 'postgresql+psycopg://nextmic:nextmic-local-only@127.0.0.1:5432/nextmic_test'`;
после тестов удалите их через `Remove-Item Env:NEXTMIC_DB_NAME` и
`Remove-Item Env:NEXTMIC_TEST_DATABASE_URL`. Без test URL интеграционные тесты локально
пропускаются; CI обязательно выполняет их на отдельной базе.

GitHub Actions проверяет качество, экспорты зависимостей, миграции и тесты PostgreSQL,
контейнерный стенд, SAST, историю Git на секреты, зависимости, образ и CycloneDX SBOM.
Машинные результаты сохраняются как артефакты запусков на 90 дней.

## Проверка части M1

После запуска стенда выполните `python3 scripts/demo_m1.py` (Windows: `py scripts/demo_m1.py`).
Сценарий использует только стандартную библиотеку Python; uv для него не требуется.
Сценарий показывает два раздельных списка, отказы без токена и на чужое удаление,
отказ на подмену владельца и разрешённое удаление. Токены не печатаются.
Можно также создать профиль через `POST /api/v1/profiles` в Swagger и ввести выданный
`access_token` в кнопку **Authorize**, затем работать с `/api/v1/library`.

## Работа команды

- [Ветки, PR, ревью, распределение областей, зависимости и миграции](CONTRIBUTING.md).
- [Архитектура и границы модулей](docs/architecture.md).
- [Проверки безопасности и оставшаяся подготовка к EK3](docs/security-checks.md).
- [Реестр находок и решений](docs/findings.md).

## Материалы проекта

- [Паспорт проекта](PROJECT.md)
- [Требования безопасности](SECURITY_REQUIREMENTS.md)
- [Модель угроз](THREAT_MODEL.md)
- [Проектные решения безопасности](DESIGN_DECISIONS.md)
- [Вклад участников](CONTRIBUTIONS.md)
- [Использование генеративного ИИ](AI_USAGE.md)

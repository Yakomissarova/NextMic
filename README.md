# NextMic

Сервер управления очередью закрытой караоке-сессии. Общая техническая основа:
Python 3.12, FastAPI, PostgreSQL 17, SQLAlchemy 2, Alembic, Docker Compose.
Реализованы M1, M2 и M3: профили с токеном, личные списки песен, сессии,
вступление по коду, роли, заявки, ответы, очередь и история выступлений.
Контракты и результаты проверок: [M1](docs/m1-contract.md), [M2](docs/m2-contract.md),
[M3](docs/m3-contract.md); [проверки M1](docs/m1-evidence.md),
[M2](docs/m2-evidence.md), [M3](docs/m3-evidence.md).

## EK3

[Индекс свидетельств](docs/evidence-index.md) · [Проверка работающего API](docs/dast.md) ·
[Реестр находок](docs/findings.md) · [Решение о выпуске](docs/release-decision.md)

Для сверки сохранённых результатов без Docker и сети выполните
`python scripts/verify_ek3.py` из корня на Python 3.12. Для живой демонстрации
запустите отдельный учебный стенд и выполните `python -m scripts.check_ek3_http`.
Сценарий оставляет в БД три тестовых профиля и две сессии.

## Запуск в Docker

Нужны Git и работающий Docker с Compose v2. Из корня клона:

```bash
cp .env.example .env
docker compose build api
docker compose up --no-build --wait --wait-timeout 180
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
Системный Python менять не нужно. Следующие команды для Bash/Zsh используют стандартные
учебные настройки БД. Миграции и настройка прав выполняются владельцем БД;
сам API запускается с ограниченной ролью `nextmic_api`.

```bash
uv sync --locked
docker compose stop api migrate
docker compose up -d --wait db
uv run alembic upgrade head
NEXTMIC_API_PASSWORD=local-api-only uv run python -m app.db.api_role
NEXTMIC_DB_USER=nextmic_api NEXTMIC_DB_PASSWORD=local-api-only uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Этот режим оставляет запущенным только контейнер БД; API работает на компьютере.
Если роль `nextmic_api` уже существует, используйте её фактический пароль в обеих
командах вместо `local-api-only`: настройка прав не меняет существующий пароль.
Не меняйте `NEXTMIC_DB_USER` в общем `.env` на роль API: Compose и миграции используют
из него владельца БД. Виртуальное окружение вручную активировать не требуется.

В PowerShell вместо двух последних команд выполните:

```powershell
$env:NEXTMIC_API_PASSWORD = 'local-api-only'
uv run python -m app.db.api_role
Remove-Item Env:NEXTMIC_API_PASSWORD
$env:NEXTMIC_DB_USER = 'nextmic_api'
$env:NEXTMIC_DB_PASSWORD = 'local-api-only'
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
# После остановки Uvicorn верните чтение владельца БД из .env:
Remove-Item Env:NEXTMIC_DB_USER
Remove-Item Env:NEXTMIC_DB_PASSWORD
```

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

## Проверка сессий и доступа M2

При запущенном стенде выполните `uv run python -m scripts.demo_m2`.
Сценарий через HTTP создаёт профили и сессию, присоединяет участника по коду,
проверяет запреты для постороннего и обычного участника, добавляет и изменяет заявку.
Затем проверяет сброс ответа при смене песни, исполнение через M3 и завершение сессии.
Тестовые профили и завершённая сессия остаются в БД, токены и код не печатаются.

Для ручной работы в Swagger создайте профиль и нажмите **Authorize** с его токеном.
`POST /api/v1/sessions` принимает `title`, `nickname` и `max_performers`;
создатель получает роль HOST. Другой профиль вступает через
`POST /api/v1/sessions/join` с `join_code` и `nickname`. В ответе `id` обозначает
участие, а `session_id` используется в адресах сессии, заявок, очереди и истории.
Автор заявки и участник, сохраняющий ответ, определяются сервером по токену.
[Маршруты и правила M2](docs/m2-contract.md).

## Проверка очереди M3

При запущенном Compose выполните из корня `uv run python -m scripts.demo_m3`.
Перед запуском проверьте, что `NEXTMIC_DB_NAME` и `NEXTMIC_DB_PORT` указывают
на ту же БД, что и у Compose. Для стандартного стенда это `nextmic` и `5432`.
После pytest удобнее открыть новый терминал без настроек тестовой БД.
Сценарий оставляет три учебных профиля и сессию. Для отдельной проверки M3 он заполняет
исходные данные сессии через локальную БД. Все шесть маршрутов M3 проверяет через HTTP.
Полный путь с созданием сессии и вступлением через API проверяет `scripts.demo_m2`.
Показывает отказ постороннему, пропуск, дуэт и конфликт при повторном завершении.

[Схема, порядок выбора и HTTP](docs/m3-contract.md) · [Проверки и разбор образа](docs/m3-evidence.md).

Compose выдаёт API отдельный логин `nextmic_api` при первом запуске миграций.
Пароль `NEXTMIC_API_PASSWORD` по умолчанию учебный. Смена переменной после создания
роли не меняет пароль в БД. Для проверки ограничений истории используйте Compose.
При ручном запуске Uvicorn задавайте процессу API `NEXTMIC_DB_USER=nextmic_api` и
его пароль через `NEXTMIC_DB_PASSWORD` после настройки роли миграционным сервисом.
Миграции и тесты требуют отдельного владельца в выделенной БД с правом создавать роли.

## Работа команды

- [Ветки, PR, ревью, распределение областей, зависимости и миграции](CONTRIBUTING.md).
- [Архитектура и границы модулей](docs/architecture.md).
- [Воспроизведение проверок безопасности](docs/security-checks.md).
- [Реестр находок и решений](docs/findings.md).

## Материалы проекта

- [Паспорт проекта](PROJECT.md)
- [Требования безопасности](SECURITY_REQUIREMENTS.md)
- [Модель угроз](THREAT_MODEL.md)
- [Проектные решения безопасности](DESIGN_DECISIONS.md)
- [Вклад участников](CONTRIBUTIONS.md)
- [Использование генеративного ИИ](AI_USAGE.md)

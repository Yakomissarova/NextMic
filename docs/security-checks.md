# Проверки безопасности EK3

Автоматически при PR и push в main выполняются качество кода, тесты PostgreSQL,
миграции, сборка и smoke стенда, Bandit (SAST), Gitleaks (вся доступная история Git),
pip-audit (runtime Python-зависимости), Trivy (образ и машинный CycloneDX SBOM).
Версии Python-зависимостей закреплены в uv.lock; Actions — полными commit SHA;
версии контейнерных сканеров указаны в workflow. Их обновление требует нового запуска.
В отчётах фиксируются checked commit, область, версии инструментов и ID собранного образа.

CI — инфраструктурная основа, а не доказательство выполнения всех SR. Политика baseline:
Bandit блокирует находки с ненулевым exit code, Gitleaks блокирует секреты,
pip-audit блокирует известные уязвимости runtime-зависимостей. Image scan блокирует
исправляемые HIGH/CRITICAL; полный JSON сохраняет в том числе остальные находки.
Это условие проверяет `scripts/check_image_report.py`: дефектный/пустой отчёт не считается
успехом; отдельные тесты проверяют блокирование и границы политики.
Неисправляемые и низкоприоритетные находки также требуют разбора в реестре при значимости.
[Критерии допуска](release-decision.md) учитывают также свойства продукта и применимость находок.

## Как повторить и сверить результаты

1. Выполнить [сценарий DAST вместе с запуском Compose](dast.md). Для проверки образа по п. 4 оставьте стенд запущенным до окончания сверки.
   После трёх демонстраций CI выполняет тот же сценарий и сохраняет JSONL и сводку.
2. [Подготовить отдельную тестовую БД](../README.md#проверки). С настроенным
   NEXTMIC_TEST_DATABASE_URL выполнить `uv run pytest -k finish_and_next_have_one_winner`
   и `uv run pytest`. Ожидаются 2 и 175 прошедших тестов. Пропуски не засчитываются.
3. [Workflow](../.github/workflows/ci.yml) задаёт точные версии, область и команды.
   В полном клоне с uv после `uv sync --locked` можно запустить
   `uv run --frozen bandit -r app -f json` и
   `uv run --frozen pip-audit -r requirements.txt --require-hashes --disable-pip --format json`.
   Для истории Git используется Gitleaks 8.30.1 с `--log-opts="--all" --redact`.
   При новом PR проверьте все семь заданий на актуальном commit.
4. Для проверки именно запущенного API до остановки стенда сравните
   `docker inspect nextmic-ek3-api-1 --format '{{.Image}}'` с
   `docker image inspect nextmic:local --format '{{.Id}}'`. При совпадении
   выполните команды ниже из корня проекта в Bash. Для PowerShell замените
   `mkdir -p reports/ek3/local` на `New-Item -ItemType Directory -Force reports/ek3/local`.
   Экспорт содержит весь образ, храните его локально.

```bash
mkdir -p reports/ek3/local
docker image save nextmic:local -o reports/ek3/local/rc.tar
docker run --rm -v "${PWD}/reports/ek3/local:/data" aquasec/trivy:0.77.0 image --input /data/rc.tar --format cyclonedx --output /data/sbom.json
docker run --rm -v "${PWD}/reports/ek3/local:/data" aquasec/trivy:0.77.0 image --input /data/rc.tar --scanners vuln --format json --output /data/trivy.json
python scripts/check_image_report.py reports/ek3/local/trivy.json
```

Сохраните ID и дату базы Trivy. Для текущего снимка результат — 343 записи,
из них 0 исправляемых HIGH/CRITICAL. После обновления базы результат может измениться.
При расхождении повторите разбор [находок](findings.md) и пересмотрите решение.
Для проверки роли через подключение API используйте SQL-функцию has_table_privilege
для current_user и обеих таблиц history_events и history_performers. Ожидаемые права
[сохранены здесь](ek3/local/runtime.json).

Срок хранения в GitHub Actions — 90 дней. [Индекс](evidence-index.md) ведёт к копиям
отчётов, закреплённым в репозитории. Выполните `python scripts/verify_ek3.py` для
офлайн-сверки снимка. Новые результаты сохраняйте отдельно от исходного снимка.

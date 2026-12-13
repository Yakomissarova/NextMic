# Индекс свидетельств EK3

[Решение о выпуске](release-decision.md) · [Находки](findings.md) · [Проверка API](dast.md) · [Вклад](../CONTRIBUTIONS.md)

## Какой кандидат проверен

Сервер NextMic, 13 декабря 2026 года. Исходный код продукта после PR №12 —
[`e4f5a1372e3e7edcc4b7aaf876477fce7a295d54`](https://github.com/Yakomissarova/NextMic/commit/e4f5a1372e3e7edcc4b7aaf876477fce7a295d54).
[Семь заданий CI](https://github.com/Yakomissarova/NextMic/actions/runs/49148336530)
прошли на этом коммите. Сценарий HTTP, два дополнительных теста и обновление CI
зафиксированы в `5ecff89c6728f9286ed30e5ea0e4c513e78acd83`. Их результаты ниже
получены локально. В сдаваемый снимок входят также отчёты и документация.
Полный SHA снимка с материалами берётся из Git при сдаче. Проверка неизменности
кода, состава и настроек продукта из корня клона должна вернуть пустой diff и код 0.

```bash
git rev-parse HEAD
git diff --exit-code e4f5a1372e3e7edcc4b7aaf876477fce7a295d54 HEAD -- app migrations Dockerfile .dockerignore compose.yaml .env.example alembic.ini pyproject.toml uv.lock requirements.txt requirements-dev.txt
python scripts/verify_ek3.py
```

Последняя команда работает без сети на Python 3.12. Она сверяет [SHA-256](ek3/SHA256SUMS),
[идентификаторы и digest из GitHub](ek3/ci/artifacts.json), внутренние хеши и commit
в run-info, JUnit, пакеты, находки и HTTP. Ожидается OK. Для независимой сверки
сравните digest с данными запуска GitHub. Локальная сверка выявляет повреждение
архива, но сама по себе не подтверждает авторство.

| Объект | Полный SHA-256 и источник |
| --- | --- |
| API, запущенный в Compose для DAST | `98fd1b93d57741d48f8174874b0fe7c92975617729c3021db5967a6343f758f4` — OCI index, [runtime.json](ek3/local/runtime.json) |
| Config этого же образа в docker save и Metadata.ImageID Trivy | `8a2abe60a770d0078477dfd76f320525287ace2cabf6a635c3e2233874d093a9` — [локальный Trivy и CycloneDX](ek3/local/image.zip) |
| CI, отдельная сборка для Trivy | `0f47c059061acd3613ad96cc7cc7c17f3acf6c967b826c51e32fd3be0aa0be53` — [image](ek3/ci/image.zip) |
| CI, отдельная сборка для демонстраций | `fbb0ed01f84fd9255a63a0e155bc6aacd2946bdd11aeefcbaa921c9e27245ae6` — [container](ek3/ci/container.zip) |

У локальной сборки перед экспортом совпали ID запущенного контейнера и тега
nextmic:local. В tar проверены index.json и ссылка Config в manifest.json.
[Стенд](ek3/local/runtime.json) содержит также ID PostgreSQL. Пересборка с обновляемым
базовым образом и системными пакетами может дать другой ID. Для него нужны новые
результаты. Тождество слоёв разных сборок не предполагается.

## Свойства и проверки

[Угрозы](../THREAT_MODEL.md) · [Требования](../SECURITY_REQUIREMENTS.md) ·
[Решения](../DESIGN_DECISIONS.md). Имена тестов доступны в [JUnit CI](ek3/ci/tests.zip)
и в [локальном JUnit](ek3/local/test-all.xml). Номера HTTP соответствуют [журналу](ek3/http/http.jsonl).

| ID и связи | Реализация и проверка | Вывод и граница |
| --- | --- | --- |
| E-01 · T-01 / SR-01 / D-01 | [Профиль](../app/modules/users/service.py), [тесты M1](../tests/integration/test_m1.py), HTTP 3–5 и [19 отрицательных проверок](ek3/http/summary.json) | В БД хранится хеш. Без токена нет доступа. Владельца действующего скопированного токена сервер отличить не может. |
| E-02 · T-02 / SR-02 / D-02 | [Список](../app/modules/library/service.py), test_two_users_have_isolated_lists_and_owner_can_delete, [HTTP 6–13](ek3/http/http.jsonl#L6-L13) | Чужая запись не удалена. Отказы и откат при ошибке записи проверены в PostgreSQL. |
| E-03 · T-03 / SR-03 / D-02 | [Вступление](../app/modules/sessions/service.py), [тесты M2](../tests/integration/test_m2.py), HTTP 18–24 и 66–68 | Участник продолжает по session_id. Чужое ведение не открывает очередь и историю. Код вступления остаётся приглашением. |
| E-04 · T-04 / SR-04 / D-02 | test_request_author_and_answer_owner_from_token, test_rename_failure_rolls_back_song_and_answers, [HTTP 28–36](ek3/http/http.jsonl#L28-L36) | Чужая правка запрещена. Переименование сбрасывает согласия, сбой откатывает изменение целиком. |
| E-05 · T-05 / SR-05 / D-03 | test_member_and_host_elsewhere_cannot_command, [тесты M3](../tests/integration/test_m3.py), HTTP 25–27, 42–49, 56–64 | Проверяется роль в конкретной сессии. Команды ведущего участнику недоступны. |
| E-06 · T-06 / SR-06 / D-04 | [Выбор](../app/modules/queue/selection.py), test_two_processes_wait_and_refresh, [две гонки](ek3/local/race.xml), [F-06](findings.md#f-06-конкуренция-finish-и-next) | Одна команда проходит. Нет активного выступления после FINISHED в проверенных порядках. Гарантия опирается на общий протокол записи. |
| E-07 · T-07…09 / SR-07 / D-04 | [Переходы](../app/modules/queue/service.py), test_rollback_on_partial_history, test_history_grants_under_runtime_role, [HTTP 49–68](ek3/http/http.jsonl#L49-L68) | История не дублируется. Пропуск сохраняет отказ. Ограничения прав проверены для роли API, владелец БД доверенный. |

## Автоматизированные проверки

[Конфигурация и команды CI](../.github/workflows/ci.yml) · [Воспроизведение](security-checks.md).
В zip-файлах CI сохранены исходные отчёты GitHub без переупаковки. В двух локальных XML
имя компьютера заменено на local. Числа тестов разных прогонов не складываются.

| ID | Первичный результат | Интерпретация |
| --- | --- | --- |
| E-08 | [Quality](https://github.com/Yakomissarova/NextMic/actions/runs/49148336530/job/151189167339), [tests](ek3/ci/tests.zip), [container](ek3/ci/container.zip) | CI прошёл, 44 unit и 129 integration, миграции и три HTTP-демонстрации. [Локально](ek3/local/test-all.xml) 175 с двумя дополнительными случаями, без пропусков. |
| E-09 | [Bandit 1.9.4](ek3/ci/sast.zip), [Gitleaks 8.30.1](ek3/ci/secrets.zip) | 0 результатов в app и 0 сигналов в 43 проверенных коммитах соответственно. Логику разграничения ролей проверяют E-01…05. Новые коммиты требуют своей проверки истории. |
| E-10 | [pip-audit 2.10.1](ek3/ci/dependencies.zip), [CycloneDX](ek3/local/image.zip) | 23 runtime-зависимости Python без известных находок. Имена после нормализации и версии всех 23 совпали с PyPI-компонентами SBOM. Инструменты разработки и системные пакеты вне этой выборки. |
| E-11 | [Trivy CI](ek3/ci/image.zip), [запущенный API](ek3/local/image.zip), [разбор F-07](findings.md#f-07-остаток-в-образе-api) | 129 компонентов в локальном SBOM. Совпали все 343 строки по пакету, версии, ID, уровню и FixedVersion. Образ PostgreSQL этим сканированием не охвачен. |
| E-12 | [DAST](dast.md), [первичные данные](ek3/http/http.jsonl) | 68 запросов, 22 операции с успехом, все 19 закрытых также с 401. Сочетания ролей и состояний проверены выборочно. |

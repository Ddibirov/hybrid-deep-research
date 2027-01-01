# Hybrid Deep Research v5 · Этап 1 · Evidence Integrity

**План утверждён.** Выполнение отражено в журнале. Цель — воспроизвести по артефактам решение о статусе конкретной версии отчёта.

## 0. Исходная точка и аудит · P0 · выполнено

- В исходной папке checkout отсутствовал. Чистая копия `Ddibirov/hybrid-deep-research` создана в `work/hybrid-deep-research`. Ветка `v5/evidence-integrity` от `5a432a7ff8c2b6ef29f6fabba04ecce1c6a3b4b3`. На старте `main` и `origin/main` совпадают с базой. Проверка — `git status -sb`, `git rev-parse main`. Зависимостей нет, изменён только `ROADMAP.md`.
- Локально на Python 3.12.16 прошли **136 тестов** через `../env/bin/python -m unittest discover -s tests -q`. Для `test_check_sources` нужен HTTP-сервер на 127.0.0.1. Исходный результат пользователя — **136 passed, 9 subtests passed**. Локально pytest отсутствует, unittest отдельно подтесты не подсчитывает.
- Причины дефектов из аудита пользователя подтверждены чтением кода. На шаге 0 новые регрессии ещё не запускались.

| Наблюдение | Где продолжать |
|---|---|
| 1. Флаг `passed` пропускает замену 1.2.3 на 9.9.9 | `finalize_report.finalize` проверяет frozen и хеши входов, доверяет флагу. `verify_report.validate` сверяет маркеры и ссылки. В обеих фикстурах C1 повторяется в тексте и таблице, C2 содержит дату. |
| 2. Пропущенные, повреждённые или чужие артефакты | Финализатор игнорирует ошибки coverage/escalations. `_source_access_status` не сверяет ID и `registry_sha256`, уже записанный `check_sources`. Результат доступа не влияет на допуск. |
| 3. Чужой источник, пропуск numeric_check, неверный знаменатель | `fact_check_claims.collect` не сверяет источник с evidence. `_numeric_precision` ищет поле из prepare в исходных claims. Старый тест проверяет лишь наличие метрики. |
| 4. Заголовок «Источники» | Общий список `report_model.SOURCES_HEADINGS` содержит только EN/ES. Его используют проверка, аннотация и оценка отчёта. |

## Предлагаемые правила

- Машинная проверка отвечает за структуру, целостность и полноту. Модель отдельно оценивает поддержку утверждения источником и соответствие всех отмеченных фрагментов утверждению. Хеши выявляют смену входов, но не доказывают истинность факта или авторство оценки.
- Привязка возникает **до оценки**. Задание, ответ и сводка сохраняют идентификатор проверенной версии. Повторный collect не может присвоить старому ответу хеш нового текста.
- Для `validated` нужны все четыре артефакта и подтверждение каждого фактического утверждения отчёта. Выборка до пяти утверждений из SKILL.md, запуск без модели и старый CLI остаются доступны. Неполная проверка даёт `unverified_gaps`. Старые результаты без привязки придётся получить заново. Флаг `--semantic-verification passed` сам ничего не подтверждает.

## Задачи

Каждый шаг — отдельный локальный коммит с регрессиями и записью результата в этом файле. P0 закрывает ложное подтверждение, P1 завершает совместимость и приёмку. Все шаги обязательны. Команды приведены для bash/zsh из корня репозитория в окружении с pytest.

### 1. Версии входов · P0 · после 0

Добавить `scripts/evidence_integrity.py` и `tests/test_evidence_integrity.py`. Переиспользовать функции из claim_ledger, source_registry, io_utils и report_model. Проверять frozen и оба исходных хеша. SHA-256 тела Markdown охватывает таблицы и источники, сохраняется при перезаписи служебной шапки и меняется при правке текста.

`python -m pytest -q tests/test_{evidence_integrity,claim_ledger,source_registry}.py`

### 2. Вердикты и числа · P0 · после 1

В `scripts/fact_check_claims.py` связать prepare и collect с отчётом, журналом и реестром. Включить в задание фрагменты с маркерами. Отклонять устаревшие, дублирующиеся и неполные ответы, чужой ID даже из того же реестра. Требовать numeric_check, для текста без чисел — `none`. Знаменатель считать по тексту claims, включая пропущенные ответы. Проверить версии, даты, несовпадения, 0/2 и 2/2.

`python -m pytest -q tests/test_fact_check.py`

### 3. Сопутствующие проверки · P0 · после 1–2

В `scripts/{check_coverage,escalations,evidence_integrity}.py` связать coverage с журналом, реестром и brief при наличии, escalations — также со сводкой вердиктов. Сверять схемы, статусы и содержимое. Для access нужны верный хеш реестра, точное множество S-ID и допустимые результаты HTTP. Отличать корректный `restricted` от отсутствия проверки.

`python -m pytest -q tests/test_{check_coverage,escalations,check_sources,evidence_integrity}.py`

### 4. Решение о статусе · P0 · после 1–3

В `scripts/finalize_report.py` добавить `--fact-check`, сверять все четыре артефакта. Обновить `fixtures/valid-{en,es}/`. Полные EN/ES проходят. Пропуск пути или файла, битый JSON, ложный статус, S999, неверный хеш, смена входа или одной копии 1.2.3 исключают `validated`. Установить приоритет `needs_review` над `coverage_gap`. CLI возвращает ненулевой код при отказе. Статусы отчёта и манифеста совпадают, манифест хранит хеши и раздельные причины решения.

`python -m pytest -q tests/test_{finalize_report,integration}.py`

### 5. Русский заголовок · P1 · независим после 0

В `scripts/{report_model,verify_report}.py` поддержать `## Источники` независимо от регистра. Сохранить EN/ES, контроль URL и неизвестных ID.

`python -m pytest -q tests/test_{verify_report,annotate_report,benchmark}.py`

### 6. Приёмка и миграция · P1 · после 4–5

В `tests/test_integration.py` запустить реальные CLI через subprocess на копиях `fixtures/`. Цепочка — freeze → verify_report → check_sources на localhost → prepare → тестовые ответы → collect → escalations и check_coverage → finalize_report → verify_report. Проверить успех, повтор, подмену версии, отказ без модели и совместимость метрик. Обновить порядок фаз 7–7.7, CLI, миграцию и повторную проверку после правок в `README.md`, `SKILL.md`, `references/verify-report-citation-format.md` и справке команд.

`python -m pytest -v tests/test_integration.py` · `python -m pytest -q tests/` · `git diff --check 5a432a7`

## Журнал и продолжение

- **Шаг 0 выполнен.** Результаты выше.
- Для продолжения сверить `git status -sb` и `git log --oneline 5a432a7..HEAD`. Читать план и файлы текущего шага. Сохранять чужие изменения. Не менять main, не пушить, не запускать платные модели и внешние исследования.
- После каждого шага записать сюда результаты тестов, ограничения и отклонения. Проверить `git diff --cached --check`, коммитить только файлы шага вместе с планом.
- Для ревью предоставить список файлов, решения и несовместимости, результаты регрессий и полного прогона, ограничения, `git diff 5a432a7..HEAD` и локальные коммиты.

- **Шаг 1 выполнен.** Воспроизведена база на pytest 9.2.0 — 136 passed, 9 subtests passed. Проверка снимка и строгого чтения JSON — 22 passed. Полный прогон — 142 passed, 9 subtests passed. Тело хешируется с LF без обрезки пробелов. Для защиты от неоднозначного JSON обновлены общие загрузчики.

- **Шаг 2 выполнен.** Регрессии fact-check — 19 passed. Полный прогон — 151 passed, 9 subtests passed. `prepare/collect` с `--report` теперь фиксируют хеши отчёта, журнала и реестра, task digest, фрагменты отчёта, source ID из evidence и обязательный numeric_check. Legacy collect без `--report` сохранён для диагностики и не используется как основание validated.

- **Шаг 3 выполнен.** Проверки артефактов и точных ID — 50 passed, 6 subtests passed. Полный прогон — 153 passed, 9 subtests passed. `source_access` сверяет registry hash и точное множество S-ID, принимает restricted как допустимый результат, требует artifact hash. Coverage и escalations получили claims/registry/fact-check identities и artifact hash. Fact-check summary также хешируется.

- **Шаг 4 выполнен.** Регрессии финализатора и fixtures — 27 passed. Полный прогон — 162 passed, 9 subtests passed. `validated` теперь требует замороженные inputs, полный fact-check с numeric_precision, валидные source_access/coverage/escalations, совпадающие identities, structural pass и semantic flag passed. Добавлен `--fact-check`, сохранился auto-discovery стандартных имён для совместимого CLI. Подмена версии отчёта, S999, неверный hash и отсутствие артефактов дают отказ. Fixtures EN/ES дополнены четырьмя артефактами.

- **Шаг 5 выполнен.** Регрессии verify/annotate/benchmark — 38 passed, 3 subtests passed. Полный прогон — 164 passed, 9 subtests passed. `report_model.SOURCES_HEADINGS` теперь включает `Источники`, распознавание сохраняет регистронезависимость и прежние EN/ES варианты.

- **Шаг 6 выполнен.** Реальный subprocess CLI chain на локальном HTTP — 5 passed. Проверены registry/ledger freeze, verify_report, check_sources, bound prepare/collect, coverage, escalations, finalize и повторный verify. Полный прогон — 165 passed, 9 subtests passed. Обновлены README.md, SKILL.md и references/verify-report-citation-format.md. Новая несовместимость задокументирована: старые semantic verdicts без report/registry identities и numeric_check требуют повторного collect.

- **Шаг 6 — корректировка integrity.** После приёмки добавлена обязательная проверка `task_sha256`, `report_alignment` и source ID каждого verdict в финализаторе. Fixtures пересозданы с task identities. Повторный полный прогон — 165 passed, 9 subtests passed.

- **Финальная полировка.** Повреждённые verdict objects и report manifest теперь дают диагностический отказ без исключения. Полный прогон после этого изменения — 165 passed, 9 subtests passed.
- **Финальный аудит ветки.** Исправлены identity frontmatter, idempotent finalization, строгая схема verdict/source_access и согласованность статусов и счётчиков артефактов. Добавлены регрессии. Финальный прогон — **173 passed, 9 subtests passed**.

- **Этап 2A выполнен локально.** Ядро отделено от обязательной привязки к Hermes: добавлены `pyproject.toml`, пакетная точка входа `hdr`, `AGENTS.md`, Codex-first Quick Start, GitHub Actions для Python 3.10–3.13 и регрессионные тесты CLI. Hermes описан как необязательный адаптер. Проверки: `177 passed`; editable install успешно создал `hdr`; wheel содержит CLI и runtime scripts; `git diff --check` чистый. Push не выполнялся.

- **Этап 2B.1 выполнен локально.** Добавлен офлайн benchmark `evidence-integrity-smoke` с четырьмя фиксированными сценариями: валидный run, подмена отчёта, отсутствие coverage и чужой source ID. Benchmark запускается через `hdr benchmark-smoke --json`, не требует модели, сети или поискового backend. Он проверяет именно исходную идею доверенного research-отчёта: целостный результат проходит, подменённый результат блокируется. Answer-quality сравнение baseline против Codex остаётся отдельным экспериментом и не выдается за уже доказанное улучшение.

## Этап 2C · P1 · Reddit reconnaissance adapter · выполнено

- **Аудит и зависимость.** В среде обнаружен `rdt` версии 0.4.1 с контрактом `rdt search QUERY --json --full-text --limit N` и стабильным JSON-envelope. Поэтому добавлен адаптер Reddit, а отдельный GitHub-клиент не дублирует уже доступный provider path.
- **Файлы.** `scripts/reddit_search.py`, `scripts/cli.py`, `tests/test_reddit_search.py`, `examples/reddit-search-response.json`, `examples/README.md`, `README.md`, `CHANGELOG.md`, `pyproject.toml`.
- **Зависимости и граница.** Адаптер использует только stdlib и внешний `rdt` по явной команде `hdr reddit-search`. `hdr recon` по-прежнему не вызывает сеть и только проверяет provider envelope. `--fixture` даёт детерминированный offline path.
- **Критерии готовности.** Нормализация rdt listing, source deduplication, совместимость с `normalize_recon`, graceful fallback для empty/rate-limit/malformed/missing provider, CLI fixture path и документация Brief versus Deep Research.
- **Проверки.** `../env/bin/python -m pytest -q tests/test_reddit_search.py tests/test_recon.py tests/test_cli.py`; затем полный `../env/bin/python -m pytest -q`, `hdr reddit-search ... --fixture ... --json`, `git diff --check`.

## CI correction after 5.5.0 · P0 · выполнено

- **Причина.** GitHub Actions installs only `.[test]`, so `rdt-cli` is absent from all Python 3.10–3.13 jobs. Tests using an injected runner still went through real executable discovery and returned `rdt executable not found` before the fake transport ran.
- **Исправление.** `scripts/reddit_search.search` now keeps executable discovery for the production path and lets an explicitly injected runner emulate an absent executable. A regression test patches `shutil.which` to reproduce the CI environment.
- **Проверки.** `PATH=/usr/bin:/bin ../env/bin/python -m pytest tests/ --tb=no -rA` — **208 passed, 13 subtests passed**. Targeted Reddit/recon/CLI tests — **20 passed**. `git diff --check` — clean.
- **Ограничение.** Hermes A2A execution remained unavailable because its SOCKS5 forwarder could not connect, so the repair and verification were run locally.

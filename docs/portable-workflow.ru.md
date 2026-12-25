# От установки до приёмки

[English](portable-workflow.md) · [Все возможности](features.ru.md)

Нужны Linux, Python 3.11 или новее и Git. Агентские клиенты устанавливаются
своим способом. На сервере используй Unix-аккаунт с доступом к проекту.

## Установка и запуск

Склонируй репозиторий или распакуй архив релиза и перейди в каталог исходников.

```sh
python3 -B agentharbor.py --version
AH_PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor"
mkdir -p "$(dirname "$AH_PREFIX")"
python3 -B install.py preview --prefix "$AH_PREFIX"
python3 -B install.py apply --prefix "$AH_PREFIX" --review YOUR_REVIEW_VALUE
AH="$AH_PREFIX/bin/agentharbor"
"$AH" --version
"$AH" setup
"$AH" start
```

Подставь значение `review` из предпросмотра. В мастере можно выбрать проект,
агента, источник задач и режим очистки. Для прямого запуска используй
`agentharbor start --project-key KEY`. [Обновление, откат и удаление](installation.md)

## Работа с задачей

Создай Git-репозиторий и первый коммит, затем выполни `agentharbor --project PROJECT init`.
Для существующего проекта с собственными файлами сначала проверь план
подключения. [Новый проект](quickstart-ru.md) · [Подключение существующего проекта](onboarding.md)

В меню выбери проект, **Tasks**, затем **Take and launch**. Агент откроется
в защищённой рабочей копии задачи. Клиент получает `AGENTHARBOR_PROJECT`,
`AGENTHARBOR_TASK` и `AGENTHARBOR_OWNER`. Статус можно читать во время работы.
Перед передачей задачи или сдачей на проверку заверши сеанс агента.

```sh
"$AH" --project "$PROJECT" tasks add --title 'Добавить проверку готовности' \
  --why 'Оператору нужен статус сервиса' --success 'Тест подтверждает готовность'
"$AH" --project "$PROJECT" workflow take TASK_ID --owner operator --agent codex
"$AH" --project "$PROJECT" workflow storage TASK_ID --owner operator --scratch
"$AH" --project "$PROJECT" workflow status TASK_ID
```

В каталоге доказательств хранятся материалы для приёмки. Временные файлы
удаляются по выбранной политике. Зарегистрируй условия хранения игнорируемых
Git результатов из рабочей копии перед сдачей. Для продолжения используй
`workflow resume`, для передачи другому исполнителю —
`workflow transfer TASK_ID --owner operator --to next-owner --summary 'Продолжить проверки'`.
Материалы рабочей копии переходят под ответственность её нового владельца.
Материалы, зарегистрированные на уровне проекта, ведутся отдельно.

Сделай коммит в рабочей копии, затем отправь его на приёмку. AgentHarbor
сохранит SHA в локальной ветке задачи либо проверит указанный `--retain-ref`.

```sh
"$AH" --project "$PROJECT" workflow submit TASK_ID --owner operator \
  --summary 'Добавлена проверка готовности' --checks 'Результат прочитан из хранилища' \
  --level effect-confirmed --environment 'изолированный проект'
"$AH" --project "$PROJECT" workflow accept TASK_ID --packet SEQUENCE \
  --reviewer reviewer --feedback 'Проверены коммит и результат теста'
```

`workflow return` возвращает пакет на доработку. Для новой сдачи создаётся
новый пакет. `workflow status` показывает пакет, историю передачи и рабочую
копию. Метки исполнителей действуют для координации в рамках аккаунта.
[Хранение рабочих копий](workspaces.md) · [Уровни доказательств](work-cycle.md)

## Диагностика, обслуживание и ночные проверки

`agentharbor --project PROJECT health --verify-backup` показывает диагностику
проекта, состояние диска, предстоящую очистку временных файлов, возраст
резервной копии и последний отчёт по заданиям. Проверка читает копию и
сверяет содержимое. `backup restore-test` открывает копию в изолированной среде.

Ночной запуск строится из явного плана команд. Сохрани план в JSON вне
рабочей копии и задай параметры своего проекта.

```json
{"jobs":[{"id":"unit","argv":["python3","-m","unittest","discover"],"timeout_seconds":120}]}
```

```sh
"$AH" --project "$PROJECT" jobs preview --plan "$PLAN" --budget-seconds 600
"$AH" --project "$PROJECT" jobs run --plan "$PLAN" --budget-seconds 600
"$AH" --project "$PROJECT" jobs report
```

На Unix-аккаунт выделяется один слот тяжёлых заданий. Команды идут
последовательно, у каждой свой таймаут, у плана общий бюджет. Для ночного
старта вызови команду из планировщика своего пользователя. Отчёт хранит
состояния и коды завершения. `cache_key` разрешает повторно зачесть успешную
проверку при совпадении чистых исходников, исполняемого файла, аргументов и
среды. Меняй ключ при изменении внешних входов. Для проверки, которую нужно
выполнять каждый раз, оставь ключ пустым, убрав поле из плана.

Если на сервере уже есть `hl`, интеграция подключает импорт проектов, общие
задачи, отправку на приёмку, состояние диска и очистки.
[Подключение к общему серверу](platform-integrations.md)

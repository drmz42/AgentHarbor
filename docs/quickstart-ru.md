# Установка и начало работы

На Windows начните с [ограниченного пилота](windows-pilot.md). Для сложной
задачи есть [пошаговая приёмка](acceptance.md). Ниже описан Linux.

AgentHarbor 0.2.0-rc.5 помогает вести задачи, разделять работу агентов и сохранять
незавершённые изменения. Нужны Linux, Python 3.11+ и Git. Root, платные сервисы,
Docker и установка системных служб для базовых команд не нужны. Автоматическое
создание сайтов и общий реестр нескольких проектов ещё не входят в эту версию.

## 1. Установите программу

Клонируйте публичный репозиторий по адресу с его страницы GitHub или скачайте
архив исходников. Каталог инструментов, установленная программа и ваш проект
должны быть разными каталогами. В каталоге исходников выполните:

```sh
python3 --version
git --version
python3 -B -m unittest discover -s tests -q
mkdir -p "$HOME/.local/share"
python3 install.py preview --prefix "$HOME/.local/share/agentharbor"
```

Прочитайте план. Скопируйте значение `review` из JSON и подставьте вместо
`REVIEW_TOKEN`:

```sh
python3 install.py apply --prefix "$HOME/.local/share/agentharbor" --review REVIEW_TOKEN
AH="$HOME/.local/share/agentharbor/bin/agentharbor"
"$AH" --version
```

Ожидаемая версия — `0.2.0-rc.5`. Установщик не меняет PATH и настройки оболочки:
используйте полный путь. Сохраните исходники для обновления и удаления.

После установки запусти `agentharbor setup` через путь к установленной
команде. В мастере можно добавить проекты, выбрать агента и настроить сроки
очистки. `agentharbor start` открывает меню проектов.
[Мастер настройки и режимы работы](launcher.md).

## 2. Подключите проект

Сначала потренируйтесь в новом пустом каталоге:

```sh
mkdir "$HOME/ah-practice"
PROJECT="$HOME/ah-practice"
"$AH" --project "$PROJECT" doctor
"$AH" --project "$PROJECT" init
"$AH" --project "$PROJECT" docs check
```

Если каталог существует, выберите другое имя. Для рабочих копий нужен Git с
начальным коммитом: пример в [подробном руководстве](getting-started.md).
В существующем проекте с инструкциями используйте другую процедуру:

```sh
"$AH" --project /absolute/existing-project onboard preview
"$AH" --project /absolute/existing-project onboard apply --review REVIEW_TOKEN
```

Нужен новый токен из этого preview. Существующие инструкции сохраняются;
конфликтующие шаблоны помещаются отдельно для ручного сравнения. Если проект уже
содержит `.agentharbor`, повторная инициализация не нужна.

## 3. Выполните первую задачу

```sh
"$AH" --project "$PROJECT" tasks add --title 'Проверить инструкции проекта' --why 'Понятный старт' --success 'docs check проходит'
"$AH" --project "$PROJECT" tasks list
```

Скопируйте ID вида `AH-...` и подставьте вместо `AH_TASK_ID`:

```sh
"$AH" --project "$PROJECT" tasks show AH_TASK_ID
"$AH" --project "$PROJECT" tasks claim AH_TASK_ID --owner learner
"$AH" --project "$PROJECT" docs check
"$AH" --project "$PROJECT" cycle review AH_TASK_ID --owner learner --checks 'docs check passed' --summary 'Инструкции проверены'
"$AH" --project "$PROJECT" tasks done AH_TASK_ID --owner learner
```

Для изменения кода нужны отдельный workspace, привязка к задаче, резервирование
файлов и проверка завершения: [руководство агента](agent-guide.md),
[жизненный цикл workspace](workspaces.md).

## 4. Передайте работу агенту

Укажите абсолютный каталог проекта, репозиторий, точный ID задачи, имя агента,
разрешённую среду и результат. Попросите прочитать `AGENTS.md` этого проекта.
Все агенты одного проекта используют один `--project`; разные проекты ведут
задачи отдельно. Не создавайте задачи одного продукта в доске другого.

CLI работает без плагинов. При необходимости подключите [MCP или Claude Code
plugin](harnesses.md). Инструкции и блокировки не заменяют системную изоляцию.

## 5. Дальнейшая работа

- [Установка и обновление](installation.md): preview перед apply; программа и
  шаблоны проекта обновляются отдельно.
- [Восстановление](recovery.md) и [контрольные копии](backups.md): не удаляйте
  состояние и блокировки ради обхода ошибки. Копия задач не заменяет бэкап сайта.
- [Локальная панель](web-panel.md): foreground-сервер на loopback; на VPS нужен
  SSH-туннель и приватный токен. Не публикуйте панель в интернет.
- [Частые проблемы](troubleshooting.md): установка, задачи, workspace и токены.

Каталог `.agentharbor/` приватный: не отправляйте его в GitHub. Отчёты
инвентаризации могут содержать имена служб и пути. Очистка изменяет только явно
одобренные зарегистрированные артефакты. Resource Guard ограничивает только
запущенные через него задания и требует systemd/cgroup. Эти модули необязательны.

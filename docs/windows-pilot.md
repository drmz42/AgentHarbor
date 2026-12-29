# Windows · локальный пилот

Нужны Python 3.11+ и Git for Windows. Проверено в Windows с Python 3.13.
Откройте PowerShell в каталоге AgentHarbor после полной распаковки ZIP.
Запускайте в доверенной локальной папке, отдельно от других проектов,
учётных записей, облачной синхронизации и посторонних процессов.

## Один запуск без установки

```powershell
python -X utf8 -B agentharbor.py --version
python -X utf8 -B tests/test_acceptance.py
```

Ожидаются версия 0.2.0-rc.5 и семь проверок с итогом OK. Маркер, Git-копии
и SQLite временные. Этот запуск не меняет настройки вашего клиента.

## Свой одноразовый проект

```powershell
$demo = Join-Path ([IO.Path]::GetTempPath()) ("ah-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $demo | Out-Null
git -C $demo init -q -b main
git -C $demo -c user.name=Demo -c user.email=demo@example.invalid commit --allow-empty -qm "Fixture"
$ah = @("-X","utf8","-B","agentharbor.py","--project",$demo)
python @ah init
python @ah docs check
$task = python @ah tasks add --title "Проверить карту проекта" --success "Карта открывается" | ConvertFrom-Json
python @ah tasks claim $task.id --owner demo
python @ah tasks show $task.id
Get-Content -LiteralPath (Join-Path $demo "docs/agentharbor/project-map.md") -Encoding utf8
```

После фактического чтения карты и успешного docs check можно выполнить

```powershell
python @ah cycle review $task.id --owner demo --checks "docs check, прочитана карта" --summary "Карта доступна" --evidence-level behavior-checked --evidence-environment "Windows fixture"
python @ah tasks done $task.id --owner demo
python @ah tasks list --all
```

Для [строгой задачи](acceptance.md) скопируйте план в каталог состояния
и используйте workflow. По умолчанию новая рабочая копия появляется рядом
с проектом. Результат удерживается на локальной ветке agentharbor/ID.
Сохраните нужные файлы перед удалением собственной учебной папки. Для
выхода закройте запущенный вами процесс MCP, если запускали его. Установка,
демон и хуки не нужны. При прерывании init сохраните незавершённую папку,
начните в новой и перенесите только свои проверенные материалы вручную.

## Границы

- Поддержаны init, docs check, tasks, cycle show/review, workflow
  take/resume/transfer/draft/check-proof/submit/status/return/accept и часть команд workspace.
  Фактический список задан в windows_pilot.py. Требуется явный абсолютный
  --project. Для Git нужна самостоятельная локальная папка .git.
- Состояние пилота помечено файлом и SQLite application_id. Не переносите
  его в Linux и не используйте для секретов. Проверки путей, блокировка
  одного задания и транзакции SQLite не заменяют ACL и изоляцию процессов.
- Клиенту с поддержкой MCP stdio можно вручную задать путь к python и массив
  аргументов `["-X","utf8","-B","ПОЛНЫЙ_ПУТЬ/agentharbor.py","--project","ПОЛНЫЙ_ПУТЬ_К_DEMO","mcp","serve"]`.
  Сначала проверьте initialize и tools/list в выбранном клиенте. Доступны
  только инструменты задач. Подключение даёт возможность изменять их.
  Испытан обмен JSON-RPC с дочерним процессом. Загрузка конкретным внешним
  клиентом не подтверждена. Ручной вариант — передать агенту критерии из
  tasks show и использовать CLI для всех действий.
- Установщик, подключение существующего проекта, фоновые задания, системный
  инвентарь, запуск клиентов, файлы handoff, web, backup, upgrade, восстановление
  и systemd остаются за пределами Windows-пилота. Полный тестовый набор
  ориентирован на Linux. В Windows запустите отдельную выборку
  `python -X utf8 -B tests/verify_windows.py -v`. Нужна поддержка тестовых
  жёстких и символических ссылок в каталоге временных файлов. Ошибки создания
  ссылок означают, что проверка не завершена.

# Contributing · Участие в разработке

## English

Use a separate Git branch and disposable project data. Read [AGENTS.md](AGENTS.md)
and the relevant guide in [the feature catalog](docs/features.md). Include the
Linux distribution, Python and Git versions, reproduction and exact checks.
Run `python3 -B -m unittest discover -s tests -q` from the checkout. Keep real
data, transcripts, private configuration and credentials out of reports.
For installed changes run the walkthroughs described in [release verification](docs/release.md).

## Русский

Работай в отдельной ветке на тестовом проекте. Прочитай [AGENTS.md](AGENTS.md)
и страницу нужного раздела из [каталога](docs/features.ru.md). В изменении
укажи дистрибутив Linux, версии Python и Git, шаги воспроизведения и проверки.
Из корня репозитория выполни `python3 -B -m unittest discover -s tests -q`.
Для изменений установки пройди сценарии из [проверки релиза](docs/release.md).
Используй синтетические данные и очищенные отчёты.

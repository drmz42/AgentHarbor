# Release verification · Проверка релиза

## English

Verify the checksum shipped alongside the archive. Unpack it and try the
[installation workflow](portable-workflow.md) in a disposable Linux project.
To reproduce the release checks from a Git checkout, run the commands below.

## Русский

Сверь контрольную сумму архива, распакуй его и испытай
[установку и запуск](portable-workflow.ru.md) на одноразовом Linux-проекте.
Следующие команды воспроизводят проверки в Git-копии исходников.

```sh
sha256sum -c SHA256SUMS
python3 -B -m unittest discover -s tests -q
sh tests/beginner_walkthrough.sh "$PWD"
sh tests/selective_walkthrough.sh "$PWD"
python3 -B tests/portable_walkthrough.py
```

See the workflow results for the exact release commit. Use a disposable runner
for Systemd acceptance. GitHub Actions also provides an installed-upgrade report.

Сверь результаты CI именно для коммита релиза. Для проверки Systemd
используется одноразовая машина. Проверка обновления установленной версии
даёт отдельный отчёт в GitHub Actions.

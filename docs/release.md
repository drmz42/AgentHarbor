# Release verification · Проверка релиза

## Local rc.5 checks

For Windows run `python -X utf8 -B tests/verify_windows.py -v` in the
source folder. On Linux retain **all** discovery and walkthrough checks
below. From a clean Git checkout, also run the exact historical upgrade
proof in a new temporary directory and check the resulting report.

```sh
proof=$(mktemp -d)
python3 -B tests/release_upgrade.py --output "$proof/upgrade.json"
python3 -B tests/check_release_upgrade_report.py --report "$proof/upgrade.json" --candidate "$(git rev-parse HEAD)"
```

These commands require the pinned fixture. Use an explicitly authorized
disposable environment for separate kernel and systemd acceptance. The
local archive contains no Git history. For its own checksums run
`python -B verify_package.py` from the extracted package root. The SHA256SUMS
example below refers to a separate upstream release checkout.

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

# Installed-upgrade baseline

`release-baseline.tar` contains only the installer, runtime modules and templates
from the accepted 0.1.0 source. It contains no `.git` directory, refs, credentials,
project databases or operational reports. It is test source, never an installer
download or an automatically activated runtime.

SHA-256: `e464a2cfef43433c7c50172c31f52a9febfe072dfab0cec46a327816688009c8`.
The upgrade runner pins this identity before extracting any entry. Both normal
update and actual interrupted-update recovery run against this baseline in
disposable prefixes, including when the candidate has a single Git commit.

Preserve this fixture when exporting a new public repository without development
history. Changing the baseline requires a separately reviewed source snapshot,
checksum, upgrade expectations and preservation checks. The baseline is covered
by the repository's Apache-2.0 license.

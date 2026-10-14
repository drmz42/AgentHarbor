# Exact private release upgrade acceptance

Status: exact private upgrade candidate accepted; shared coordination owns closure.

Verify actual installation from immutable private v0.1.0 to the current candidate,
without replacing version strings or deleting project state. The two disposable
paths cover normal update and real child exit before manifest commit, reviewed
orphan adoption, retained old executable releases and usable old/new launchers.
Task dependencies/claims/reviews, custom configuration, owner docs, independent
Guard state and unknown prefix notes survive executable update. Managed templates
refresh only after a separate review, preserving owner/config/database bytes.

Owners: `docs/installation.md`, `tests/release_upgrade.py`,
`tests/check_release_upgrade_report.py` and `.github/workflows/release-upgrade.yml`.
Report source hashes and exact workflow/artifact identities before acceptance.
Do not tag, publish or activate a real installation from this test result alone.
No new model sessions or external account changes are part of this work.


Local source-bound normal/recovery walker passed both cases;340 native tests and
three report-checker regressions passed. Original local report retained privately;
reviewed safe copy: `docs/evidence/release-upgrade-20261014.json`. Exact-candidate
Python3.11-3.13 CI and original report artifacts are recorded separately.


Exact `f66e8b73577a479bdd8cde11a689197c7dabfb6e` passed Tests38507872364,
Systemd38507872401(all10), Beginner38507872360 and Release upgrade38507872359.
Original upgrade artifacts11868467528/11868198197/11868806022 (Python3.11-3.13)
and Systemd11868417954 are retained privately; all exact-source checkers passed.
Canonical provenance: `docs/evidence/release-upgrade-ci-20261014.json`. This
prepares the validated candidate; no tag/version promotion or real activation.

# Release checklist

1. `main` is green in CI: types, lint, tests, three browsers, containers, restore, secret scan, known vulnerabilities.
2. `uv run python scripts/check_docs.py` finds nothing.
3. Migrations ran up, down and up; a backup of the last version was restored into the new one.
4. `uv run pytest -m external tests/external` passed on the day, or the failing source is named in the notes.
5. [KNOWN LIMITATIONS](KNOWN_LIMITATIONS.md), [FEATURES](FEATURES.md) and [CHANGELOG](../CHANGELOG.md) are true.
6. Somebody other than the author reviewed calculations, separation of users, licences and the Persian text.
7. Every box that applies in [COMPLIANCE](COMPLIANCE.md) is ticked.
8. The owner approves. Then tag, build, deploy as in [DEPLOYMENT](DEPLOYMENT.md), and open `/ready`.
9. Sign in, add a transaction, download a report, and delete the test account on the real server.
10. To go back: restore the backup and start the earlier image ([OPERATIONS](OPERATIONS.md#restore)).

Points 6, 7 and 8 are open for the present version.

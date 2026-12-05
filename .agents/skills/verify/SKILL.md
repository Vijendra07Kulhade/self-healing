---
name: verify
description: Verify the self-healing project with Ruff, pytest, and build checks, using agent-skills debugging-and-error-recovery to investigate failures.
---

Run from the repository root. Read `pyproject.toml`, `README.md`, and
`tests/conftest.py` for current verification prerequisites. Run and record each check:

```sh
uv run --frozen ruff check src tests
uv run --frozen ruff format --check src tests
uv run --frozen pytest tests/unit -q
uv run --frozen pytest tests/integration -q
uv build
```

Integration fixtures truncate data. Use only a disposable PostgreSQL database
whose name ends in `_test`. The default local database is `harness_test` on port
55432; `HARNESS_TEST_DATABASE_URL` overrides it. Follow the README's test-database
setup as needed and report an unavailable database as blocked verification.

For unexpected failures, load and follow the installed
`agent-skills:debugging-and-error-recovery` skill; report if it is unavailable.
Keep verification focused on checks and diagnosis, applying fixes when requested.
Preserve existing tests and checks. Report commands, counts, failures, and blocked
checks honestly. Scripted model tests do not establish live provider execution
or completion of all proposed V1 contracts.

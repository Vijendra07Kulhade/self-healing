---
name: install
description: Build this self-healing project's Docker images, prepare local configuration, and run automated quality checks. Use for project setup, not Codex skill or plugin installation.
---

Work from the repository root. Read `README.md`, `Dockerfile`, `compose.yaml`,
`.env.example`, and `config/example.json`. Check `docker --version`,
`docker compose version`, and `docker info` to confirm Docker Compose and a running
engine are available. Host Python and uv are not required; application dependencies
are installed from `uv.lock` inside the image. If Docker is unavailable, report
the blocker rather than switching to a host installation.

Create `.env` from `.env.example` and `config/local.json` from
`config/example.json` only if each destination is absent. Preserve existing
configuration. Leave credentials as placeholders and report required values
without printing existing secrets. Compose sets the container database hostname
to `postgres`; `HARNESS_DOCKER_DATABASE_URL` optionally overrides its internal URL.
Keep the lockfile unchanged.

Validate Compose without printing interpolated credentials, build the shared
application and checks images, and verify entry points in disposable containers:

```sh
docker compose config --quiet
docker compose --profile install-checks build api checks
docker compose run --rm --no-deps api self-healing-api --help
docker compose run --rm --no-deps worker self-healing-worker --help
```

Run the automated quality checks inside the checks image:

```sh
docker compose run --rm --no-deps checks ruff check src tests
docker compose run --rm --no-deps checks ruff format --check src tests
docker compose run --rm --no-deps checks pytest tests/unit -q -p no:cacheprovider
docker compose --profile install-checks up -d --wait postgres-test
docker compose run --rm checks pytest tests/integration -q -p no:cacheprovider
docker compose run --rm --no-deps checks uv build --out-dir /tmp/dist
```

The `postgres-test` service uses a disposable `harness_test` database on private
container networking, with temporary storage independent of the application
database. Integration fixtures truncate data; use only this disposable database.
After tests, stop and remove only `postgres-test`, including after a failure:
`docker compose rm --stop --force postgres-test`. Preserve application containers
and volumes. Record every check's result; do not hide failures behind later
successful commands.

Use the installed `agent-skills:source-driven-development` workflow if resolving
setup questions beyond the documented commands; report it if unavailable.
Use `agent-skills:debugging-and-error-recovery` to diagnose unexpected failures.
Report builds, entry points, each quality check and test count, configuration
created or preserved, and remaining database/provider prerequisites. Application
startup and live provider checks belong to `$verify`; installation runs only
disposable checks and must not start the application stack or make model calls.

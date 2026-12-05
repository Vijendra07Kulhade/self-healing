---
name: install
description: Build this self-healing project's Docker image and prepare local configuration. Use for project setup, not Codex skill or plugin installation.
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
application image, and verify its entry points in disposable containers:

```sh
docker compose config --quiet
docker compose build api
docker compose run --rm --no-deps api self-healing-api --help
docker compose run --rm --no-deps worker self-healing-worker --help
```

`--no-deps` keeps PostgreSQL and application services stopped during verification.
The image contains application dependencies; host-based development tools are
available through the optional setup documented in `README.md`.

Use the installed `agent-skills:source-driven-development` workflow if resolving
setup questions beyond the documented commands; report it if unavailable.
Report build and entry-point verification results, configuration created or
preserved, and remaining database/provider prerequisites. Start services with
`docker compose up -d --wait` only when asked to run the application. API/worker
startup applies runtime migrations; installation must not start them or make
live model calls.

---
name: verify
description: Start the self-healing Docker stack and verify the running API and agent harness with HTTP smoke checks, including the configured live model provider.
---

Work from the repository root. Read `README.md`, `compose.yaml`, and the API
schemas. `$install` owns lint, formatting, unit/integration tests, and package
builds. `$verify` checks the installed application at runtime.

Check Docker availability, validate Compose without displaying credentials, and
check effective model/token configuration without printing secret values.
Preserve `.env` and `config/local.json`. Report missing installation or credentials
as blockers. Use the configured provider for the live check.

Start the application stack and inspect its services:

```sh
docker compose config --quiet
docker compose up -d --wait
docker compose ps
curl --fail-with-body --silent --show-error http://127.0.0.1:8000/healthz
```

Use curl or an equivalent HTTP client for these runtime checks. Read tokens from
the environment inside the API container (or privately parse `.env`); keep them
out of command arguments, output, and saved reports. Use the configured principal
and scope; include `X-Harness-Scope` if necessary.

1. Confirm `/healthz` returns HTTP 200 and `{"status":"ok"}`.
2. Confirm unauthenticated `/v1/incidents` is rejected and an authenticated request
   succeeds. Check `/v1/coding-work` without claiming work.
3. Submit one small investigation to `POST /v1/triggers`, with authentication and
   a fresh idempotency key. Use the configured example source if available; report
   when a custom source prevents a safe smoke investigation. Invoking `$verify`
   authorizes this live provider check and its normal model charges, as well as
   durable run/evidence/incident records produced by the investigation.
4. Require HTTP 202, capture `run_id` and `status_url`, and poll that URL with a
   bounded deadline. Reuse the same run while diagnosing or retrying a read;
   avoid creating duplicate paid investigations. Report progress at least every
   minute. A queued/running run alone does not establish harness success.
5. Require `completed`, a structured result, model-call usage, and evidence/tool
   execution for the requested investigation. A failed, cancelled, budget-exhausted,
   waiting, or timed-out run is an incomplete/failed harness check. For a timeout,
   request cancellation of this smoke run and report its last observed state.

For failures, load `agent-skills:debugging-and-error-recovery`, inspect the run
result and relevant API/worker logs, and report the concrete cause with secrets
redacted. Do not silently change the selected model or application code to pass.
Check final service state and leave the stack running unless asked to stop it.
Report API health, authentication, worker/run outcome, run id, provider limitations,
and any blocker. Distinguish healthy containers from successful live execution.

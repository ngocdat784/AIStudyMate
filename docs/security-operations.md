# Bảo mật, triển khai và vận hành

## Authentication and authorization

- Production requires `APP_ENV=production`, PostgreSQL `DATABASE_URL`, an
  `ALERT_AUTH_SECRET` of at least 32 characters, rate limiting enabled, and
  HTTPS app/CORS origins.
- Passwords are hashed; browser/API authentication uses bearer tokens backed
  by revocable database sessions. Tokens expire after 12 hours. Password reset
  tokens expire after 30 minutes.
- New self-signups are `viewer`. Admin/operator-only routes reject viewers;
  Plant-scoped operations also check the caller's access assignments.
- Login uses a rate limit and temporary lockout after repeated failures.
- Remove the one-time bootstrap token after first-admin setup. Never commit
  `.env`, provider keys, database URLs, or user tokens.
- Use exact HTTPS CORS origins, not a wildcard with credentials. Frontend API
  calls should use the same-origin rewrite; keep `BACKEND_INTERNAL_URL` on the
  server side.
- Operational detail endpoints `/api/ops/health` and `/api/ops/metrics` are
  administrator-only.

## Deployment and configuration

Follow [M11 Railway/Vercel deployment](../README.md#m11-railway-and-vercel-deployment)
and keep staging isolated from production. Run `python -m alembic upgrade head`
as a reviewed pre-deploy step. Monitor `/health/ready` after the migration and
deployment; `/health/live` does not prove that the database is ready.

Set `GEMINI_API_KEY` only when using Gemini features. Set
`GEMINI_REQUEST_TIMEOUT_MS` to a bounded value from 1,000 to 120,000 ms; the
hardware comparison path has a shorter timeout. One request may be retried,
so request timeout is not an end-to-end operation deadline.

## Monitoring and support evidence

| Signal | Where to inspect |
| --- | --- |
| API process | `/health/live` |
| Database readiness | `/health/ready` |
| Database pool/latency | Admin `/api/ops/health` |
| HTTP counts and process-local latency buckets | Admin `/api/ops/metrics` |
| Worker state, queued/failed jobs, expired leases | Admin `/api/ops/health` |
| Scheduler status and next execution | Admin `/api/ops/health` |
| AI counts, error status, duration, token/cost data if configured | Admin `/api/ops/health` and `/api/ops/metrics`; AI audit records |
| Request-level error trace | Structured backend logs using `X-Request-ID` |
| Platform CPU/RAM and deployment state | Railway and Vercel dashboards |

These app metrics are not a centralized multi-replica time-series system.
Configure platform alerts and aggregate metrics externally for production SLOs.
Do not include secrets or raw uploads in support evidence.

## Backup, restore, rollback

- Enable Railway PostgreSQL automated backups/PITR as supported by the
  selected plan and set retention/access controls.
- Independently run and protect the repository's checksum-verified backup
  procedure; keep backups encrypted and separated from the database account.
- Restore only into a new isolated, empty database first. Validate Alembic
  revision and representative application records before any cutover.
- Synthetic backup/restore rehearsal is not evidence that a production backup
  is complete or that a recovery-time objective is met.
- Roll back app deployments to known-good versions. Do not automatically
  downgrade schema; prefer reviewed forward migrations if data/schema has
  changed.

## Maintenance checklist

### Each release

- Confirm CI tests, migration checks, frontend lint/build, and container builds
  passed.
- Review schema migration SQL and backward compatibility.
- Back up production data and capture current application image/revision.
- Deploy staging, smoke-test readiness and key workflows, then request the
  protected production environment approval.
- Confirm worker/scheduler ownership, queue health, AI failure rates, and
  dashboard behavior after rollout.

### Periodically

- Run an isolated restore rehearsal and record the results.
- Review user roles, Plant assignments, bootstrap token removal, provider
  keys, CORS origins, and secret rotation.
- Inspect failed/expired jobs, alert delivery, scheduler timing, storage and
  PostgreSQL connection usage.
- Re-run QA against reviewed ground truth; keep target KPIs separate from
  observed sample results.
- Review knowledge-base source/license metadata before adding new external
  material.

## Troubleshooting

| Symptom | Checks |
| --- | --- |
| Frontend loads but API calls fail | Check Vercel `BACKEND_INTERNAL_URL` for the right environment, Railway deployment, `/health/ready`, and same-origin `/api` rewrite. |
| CORS/preflight error | Confirm exact HTTPS frontend origin in `CORS_ALLOWED_ORIGINS`; avoid trailing path/query and unintended preview domains. |
| `401` or repeated login failure | Confirm correct environment/database, account status, password, token expiry and session revocation. Never copy a production database into staging casually. |
| `403` on analysis or monitoring | Check role and organization/factory/department/Plant scope; some hardware operations require admin/operator. |
| File rejected | Confirm supported extension, parser limits, file content, row/column cap, workbook structure, and multi-file total-size limit. Extension alone does not guarantee extractability. |
| AI output missing | Check `GEMINI_API_KEY`, provider status, AI audit status and timeout/retry logs. Deterministic calculations may still be available. |
| Job remains queued or fails | Inspect admin job counts, worker state, lease expiry, retry attempts and Railway logs. Check PostgreSQL connectivity and worker enablement. |
| Alerts not arriving | Check scheduler status, due dataset, alert rules, notification preferences/channel configuration, and delivery attempts. |
| Report export denied | Check the report approval/publication state, organization/Plant scope, user role, and direct-export setting. |
| Migration or readiness failure | Stop rollout; inspect Railway pre-deploy logs, `DATABASE_URL`, current Alembic revision, DB connectivity and migration constraints. Do not restore over the live DB as first response. |
| Unexpected HTTP 500 | Record timestamp, route and response `X-Request-ID`; find the matching structured log event. Share no secrets or raw customer files. |

When uncertain, preserve the current database, stop automated retries only
through the established operator process, and escalate with sanitized request
IDs/log metadata.

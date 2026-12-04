# API reference

## Interactive contract

- Swagger UI: <https://aistudymate-production.up.railway.app/docs>
- ReDoc: <https://aistudymate-production.up.railway.app/redoc>
- OpenAPI JSON: <https://aistudymate-production.up.railway.app/openapi.json>

The live OpenAPI document describes the deployed version. For a local checkout,
run the backend and open `/docs`; request models and route implementations are
the source of truth. Most upload requests use `multipart/form-data`, while
configuration and state updates use JSON.

For step-by-step Swagger usage and request examples by API group, see the
[Swagger testing guide](swagger-testing-guide.md).

## Authentication

Protected routes use a bearer token in the `Authorization` header:

```http
Authorization: Bearer <access_token>
```

Sign-up creates a `viewer`; administrators can bootstrap the first admin only
when `ALERT_BOOTSTRAP_TOKEN` is configured and no admin exists. Keep that
bootstrap token secret and remove it after initial setup.

```http
POST /api/monitoring/auth/signup
Content-Type: application/json

{
  "email": "operator@example.com",
  "display_name": "Operator",
  "password": "<at-least-12-characters>"
}
```

```http
POST /api/monitoring/auth/login
Content-Type: application/json

{
  "email": "operator@example.com",
  "password": "<password>"
}
```

Successful authentication returns `access_token`, `token_type`, and user
information. Account login is rate-limited; repeated failures can temporarily
lock the account. Never place tokens in URLs or source control.

## Route groups

| Prefix or path | Purpose | Access notes |
| --- | --- | --- |
| `/health/live`, `/health/ready` | Process liveness and database readiness | Public operational checks |
| `/api/ops/health`, `/api/ops/metrics` | Database pool, jobs, scheduler, integrations, AI and HTTP metrics | Admin only |
| `/api/monitoring/*` | Auth, users, scopes, snapshots, alert rules/events, notifications, dashboard | Most data routes require auth; admin/operator and Plant ACL apply to writes |
| `/api/hardware/*` | Hardware parse/analyze, comparison, trends, multi-file, jobs, schema and report export | Router generally requires admin/operator; some output is owner/Plant scoped |
| `/api/history/*` | List, retrieve, and delete analysis history | Auth required; user sees own records, admin can see across users |
| `/api/production/*`, `/api/quality/*` | Production and quality analyses | Admin/operator |
| `/api/machine-intelligence/*`, `/api/material-intelligence/*`, `/api/predictive-intelligence/*`, `/api/root-cause/*` | Domain analyses | Auth/role checks; consult OpenAPI for each route |
| `/api/system-integration/*` | Integrated six-domain analysis | Admin/operator; CSV/XLSX input, bounded row count |
| `/api/enterprise-intelligence/*` | Cross-domain enterprise overview | Authenticated and Plant-scoped |
| `/api/integrations/*` | File connector registry, preview, sync, and run history | Authenticated; selected operations require admin/operator and Plant access |
| `/api/improvements/*` | Improvement case lifecycle | Authenticated reads, admin/operator writes with Plant scope |
| `/api/reports/*` | Governed reports, versions, approvals, publication, export | Authenticated; writes/approval roles and scope apply |

### Hardware routes commonly used by the UI

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/hardware/analyze` | Analyze one supported hardware file |
| `POST` | `/api/hardware/jobs` | Queue long-running hardware analysis |
| `GET` | `/api/hardware/jobs` | List jobs visible to the caller |
| `GET` | `/api/hardware/jobs/{job_id}` | Get visible job state/result |
| `POST` | `/api/hardware/analyze-multiple` | Analyze 2–10 files; total upload capped at 25 MiB |
| `POST` | `/api/hardware/compare` | Compare selected hardware models in a file |
| `POST` | `/api/hardware/compare-periods` | Compare date intervals for dated KPI data with `Production`; inventory-only files use `/api/hardware/compare` |
| `POST` | `/api/hardware/trends` | Analyze explicit temporal observations |
| `GET` | `/api/hardware/standards` | Get current standards pack metadata |
| `POST` | `/api/hardware/telemetry/validate-schema` | Validate a supplied instance against a supplied JSON Schema |
| `POST` | `/api/hardware/export` | Direct hardware report export when enabled by an admin |

Supported single-file extensions currently include CSV, XLSX, PDF, DOCX, JSON,
XML, TXT, LOG, HTML/HTM, PNG/JPG, Parquet, Prometheus text, and OpenMetrics.
Successful file classification does not guarantee every embedded format or
page/table is extractable. Main parser limits include 100,000 rows and 500
columns. The multi-file endpoint caps the batch at 10 files and 25 MiB total.
Manufacturing-compatible files return `analysis_type: manufacturing_multi_file`
with normalized merged rows and a `dataset_id`. Hardware inventory or
standards-test workbooks return `analysis_type: hardware_multi_file` with
per-file analyses; different schemas are not concatenated into one table, and
this response has no trend `dataset_id`.

### History and operations examples

```http
GET /api/history?page=1&page_size=20
GET /api/history/{analysis_history_id}
GET /api/ops/health
GET /api/ops/metrics
```

Operational endpoints require admin credentials. Treat their output as
operational data, not a public status feed; the HTTP request metrics are
process-local and need aggregation outside the process when multiple workers
are used.

## Responses and errors

Success response shapes are endpoint-specific and described in OpenAPI. Error
responses commonly use FastAPI's `{"detail": ...}` form, but not every legacy
route uses one shared response envelope.

| HTTP status | Typical meaning |
| --- | --- |
| `400` | Invalid operation or too few/many inputs |
| `401` | Missing/invalid credentials |
| `403` | Role, Plant scope, or feature setting denies the operation |
| `404` | Resource not found or intentionally hidden by access control |
| `409` | Duplicate or conflicting state |
| `413` | File exceeds a parser/upload limit |
| `422` | Validation, unsupported content, or incompatible scope |
| `429` | Rate limit or per-user queue limit |
| `500` | Unexpected server failure |
| `502` / `503` | External AI/provider failure or temporarily unavailable service |

For server errors, retain the response's `X-Request-ID` and provide it to an
administrator. Do not send passwords, bearer tokens, API keys, or sensitive
uploaded contents in a support request.

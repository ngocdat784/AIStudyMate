# System architecture and database design

## System architecture

```mermaid
flowchart TD
    Browser[Browser and Next.js frontend]
    Rewrite[Same-origin /api rewrite]
    API[FastAPI API]
    Auth[Authentication, RBAC, Plant ACL]
    Parser[File parsers and normalization]
    Rules[Deterministic analyzers and rules]
    AI[Optional AI interpretation and reasoning]
    Jobs[PostgreSQL-backed analysis workers]
    Scheduler[Monitoring scheduler]
    DB[(PostgreSQL)]
    KB[Versioned project knowledge pack]

    Browser --> Rewrite --> API
    API --> Auth
    Auth --> Parser
    Parser --> Rules
    Rules --> AI
    Parser --> DB
    Rules --> DB
    AI --> DB
    API --> Jobs
    Jobs --> Parser
    Jobs --> DB
    Scheduler --> DB
    Rules --> KB
    AI --> KB
```

### Request and analysis flow

1. The Next.js app sends browser requests to same-origin `/api/...`; its
   server-side rewrite forwards them to the backend without exposing the
   backend origin as a browser setting.
2. FastAPI validates authentication, role, rate limit, and (where applicable)
   organization/Plant access before executing the route.
3. Parsers retain raw source values and produce normalized tables/records.
   Deterministic calculations, domain analyzers, and schema validation produce
   evidence and warnings.
4. Optional Gemini interpretation consumes selected derived context. It may
   be unavailable without removing deterministic results.
5. Results, provenance, job state, audit and monitoring records are persisted
   to PostgreSQL according to the route's contract.

The backend is organized around route modules in `backend/app/routes/`,
domain/service modules in `backend/app/services/`, SQLAlchemy models in
`backend/app/models/`, and Alembic migrations in
`backend/migrations/versions/`. The versioned hardware knowledge pack lives
under `knowledge_base/`. Frontend pages live under `frontend/app/`.

The application currently starts its PostgreSQL-backed hardware job workers
and monitoring scheduler from the API service process. The scheduler uses a
PostgreSQL advisory lock to avoid multiple active scheduler owners. This is
not yet a separately deployable worker topology. Keep replicas/worker counts
within the measured capacity of the database.

### Deployment topology

Production deployment targets are Vercel (Next.js) and Railway (FastAPI plus
PostgreSQL). Use a separate Railway database/environment for staging.
Railway's `PORT` is used by the backend container. Alembic migration must run
as a pre-deploy step and fail the deployment if it fails. See the [M11
deployment guide](../README.md#m11-railway-and-vercel-deployment).

## Database design

PostgreSQL is the production system of record. Schema changes are made through
Alembic migrations; do not treat ORM metadata or `create_all()` as a
production migration procedure. Flexible columns use SQLAlchemy `JSON` where
declared; do not assume every such column is PostgreSQL `JSONB`.

### Conceptual ER diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ FACTORIES : contains
    FACTORIES ||--o{ DEPARTMENTS : contains
    FACTORIES ||--o{ PLANTS : locates
    DEPARTMENTS ||--o{ PLANTS : scopes
    PLANTS ||--o{ LINES : contains
    PLANTS ||--o{ MONITORING_DATASETS : owns
    LINES ||--o{ MONITORING_DATASETS : optionally_scopes
    PLANTS ||--o{ ALERT_RULES : configures
    ALERT_RULES ||--o{ MONITORING_ALERTS : triggers
    PLANTS ||--o{ MONITORING_ALERTS : scopes
    MONITORING_ALERTS ||--o{ ALERT_STATUS_HISTORY : records
    ALERT_USERS ||--o{ AUTH_SESSIONS : authenticates
    ALERT_USERS ||--o{ ANALYSIS_HISTORY : creates
    ALERT_USERS ||--o{ HARDWARE_ANALYSIS_JOBS : owns
    PLANTS ||--o{ HARDWARE_ANALYSIS_JOBS : optionally_scopes
    PLANTS ||--o{ INTEGRATION_CONNECTORS : scopes
    INTEGRATION_CONNECTORS ||--o{ INTEGRATION_SYNC_RUNS : records
    MONITORING_DATASETS ||--o{ INTEGRATION_SYNC_RUNS : may_receive
    PLANTS ||--o{ IMPROVEMENT_CASES : scopes
    GOVERNED_REPORTS ||--o{ GOVERNED_REPORT_VERSIONS : versions
    GOVERNED_REPORT_VERSIONS ||--o{ GOVERNED_REPORT_EDITS : audits
```

The diagram is a domain-level view of the principal foreign-key relations;
join tables, optional references, and every delete rule are defined in the
SQLAlchemy models and migrations.

### Table catalog

| Area | Tables | Responsibility |
| --- | --- | --- |
| Identity and security | `alert_users`, `auth_sessions`, `password_reset_tokens`, `user_action_audits`, `application_settings`, `api_rate_limit_buckets` | User identities/roles, hashed session/reset tokens, audit events, settings, rate-limit windows |
| Organization and access scope | `organizations`, `factories`, `departments`, `monitoring_plants`, `monitoring_lines`, `alert_user_factories`, `alert_user_departments`, `alert_user_plants` | Organization tree, production assets, and user-to-scope assignments |
| Monitoring | `monitoring_datasets`, `alert_rules`, `monitoring_alerts`, `alert_status_history`, `alert_notifications`, `alert_deliveries` | Snapshots, scheduled evaluations, alert lifecycle, notification delivery |
| Hardware analysis | `analysis_history`, `hardware_analysis_jobs`, `hardware_dataset_cache`, `ai_audit_logs` | Saved output/provenance, queued input/results, expiring merged datasets, AI call audit |
| Integrations | `integration_connectors`, `integration_sync_runs` | File connector mappings and per-upload validation/lineage |
| Improvement and reports | `improvement_cases`, `governed_reports`, `governed_report_versions`, `governed_report_edits` | Tracked corrective work and reviewed/versioned reports |

### Data and retention notes

- `hardware_analysis_jobs.input_file` is a PostgreSQL binary field while a job
  is pending/running. Successful worker completion clears the input payload.
  This is not an object-storage service or an archive.
- `analysis_history.result_data`, analyzer evidence, job results, integration
  lineage, and some monitoring records are flexible JSON values. Apply database
  backups, access control, and retention policies to those records as well as
  relational columns.
- User credentials are stored as password hashes. Session and reset secrets
  are stored as digests, not as the bearer/reset token.
- `analysis_history` stores source hash, algorithm version, AI status, scope,
  and evidence when provided by the relevant analysis route.
- Cross-table deletion behavior varies (`CASCADE`, `SET NULL`, `RESTRICT`).
  Check the migration and model before deleting production organizations,
  users, plants, or reports.
- Inspect the live schema with `python -m alembic current` and the migration
  history with `python -m alembic history` from `backend/`. Do not edit
  production rows to work around a missing migration.

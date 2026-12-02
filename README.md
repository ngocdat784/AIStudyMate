# AIpicture
HardwareAI application workspace.

## Frontend API proxy targets

The frontend proxies browser API requests through its same-origin `/api` route.
By default, `next dev` targets the local backend at
`http://127.0.0.1:8000`; Vercel production and preview builds target the Railway
backend at `https://aistudymate-production.up.railway.app`.

The target can be overridden per environment with `BACKEND_INTERNAL_URL`.
Set it to the Railway origin in Vercel's Environment Variables for Production
and Preview, then redeploy. Keep it server-side; do not expose it through a
`NEXT_PUBLIC_*` variable.

For local development, start the backend on port 8000, then start the frontend.
To use Railway instead, set `BACKEND_INTERNAL_URL` in
`frontend/.env.local` to the Railway origin and restart Next.js:

```powershell
cd D:\AIpicture\frontend
npm run dev
```

When using the local target, data goes to the local backend's configured
database. When using Railway, data goes to Railway's database. A Cloudflare
tunnel to the local frontend still uses the local target because Next.js
forwards API requests server-side.

## Railway backend build

The backend Dockerfile copies both `backend/` and the repository-root
`knowledge_base/` directory. In the Railway backend service, keep the Root
Directory at `/` and set the Dockerfile path to `/backend/Dockerfile`
(builder: Dockerfile). Do not set the Root Directory to `/backend`; doing so
removes the root knowledge base from the Docker build context. Confirm the
deployment is using a commit that includes the tracked `knowledge_base/`
directory.

## Local deployment with Docker Compose

See the [backend deployment guide](./backend/README.md#13f-docker-deployment-and-environments)
for Docker Compose setup, environment and secret configuration, CI image
publishing, PostgreSQL backup/restore, and release rollback procedures.

## M11. Railway and Vercel deployment

The configured public production endpoints are:

- Frontend: <https://ai-study-mate-eosin.vercel.app>
- Backend: <https://aistudymate-production.up.railway.app>

The frontend uses a same-origin `/api/*` rewrite to the backend. Keep
`BACKEND_INTERNAL_URL` server-side in Vercel; do not set
`NEXT_PUBLIC_API_URL` for this arrangement.

### Configure Railway

Create separate Railway `staging` and `production` environments. Each must
have its own PostgreSQL service/database; never point staging at production.
For the backend service:

1. Keep the repository root as the build context and set the Dockerfile to
   `backend/Dockerfile`. The image also copies the root `knowledge_base/`.
2. Set the pre-deploy command to `python -m alembic upgrade head`. A failed
   migration must block application startup.
3. Use `/health/ready` as the service health-check path. The image listens on
   Railway's `PORT` (falling back to 8000 locally).
4. Configure the environment variables below in each environment. Use the
   Railway private Postgres connection reference for `DATABASE_URL`.

Required production settings:

```text
APP_ENV=production
APP_BASE_URL=https://ai-study-mate-eosin.vercel.app
CORS_ALLOWED_ORIGINS=["https://ai-study-mate-eosin.vercel.app"]
DATABASE_URL=<private Railway PostgreSQL URL>
ALERT_AUTH_SECRET=<independent random secret, at least 32 characters>
SECURITY_RATE_LIMITS_ENABLED=true
ALERT_SCHEDULER_ENABLED=true
HARDWARE_ANALYSIS_JOBS_ENABLED=true
HARDWARE_ANALYSIS_JOB_WORKERS=2
```

Set `GEMINI_API_KEY` only when AI-provider features are enabled. Remove
`ALERT_BOOTSTRAP_TOKEN` after creating the initial administrator. The API
process starts the background workers and monitoring scheduler; the scheduler
uses a PostgreSQL advisory lock. Begin with one Railway backend replica and
measure before scaling.

### Configure Vercel

Set the project root directory to `frontend`. Configure
`BACKEND_INTERNAL_URL` separately for Production and Preview:

- Production: `https://aistudymate-production.up.railway.app`
- Preview: the Railway staging service's public origin

The value is an origin only (no `/api` suffix). Keep API calls same-origin so
the Next.js rewrite forwards browser requests and auth cookies to Railway.
Deployments may use Vercel's environment-specific preview/production
settings.

### Configure GitHub Actions

Create GitHub Environments named `staging` and `production`. Add the following
environment-scoped secrets:

- `RAILWAY_TOKEN`: project token scoped to that Railway environment.
- `VERCEL_TOKEN`: deployment token for the Vercel team/project.

Add these environment-scoped variables:

- `RAILWAY_PROJECT_ID`, `RAILWAY_SERVICE_ID`, `RAILWAY_ENVIRONMENT`
- `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`
- Staging only: `STAGING_BACKEND_URL` (the staging backend origin)

Set required reviewers and restrict allowed deployment branches to `main` for
the GitHub `production` environment. A push to `main` runs all CI gates, then
deploys and probes staging. Run the CI workflow manually from `main` to request
production; the reviewer approval is required before either production service
is changed. The workflow deploys Railway first, checks database readiness,
builds Vercel without changing the production domain, probes that deployment,
then promotes it and checks the public URL.

### Monitoring, backup, and rollback

[`production-health.yml`](./.github/workflows/production-health.yml) checks
Railway liveness/readiness and the Vercel homepage on a 15-minute schedule;
failures appear as failed GitHub Actions runs (notifications follow each
user's GitHub settings). Railway Metrics cover backend resources and database
usage; the Vercel dashboard covers frontend deployments and project usage.
Admin-only `/api/ops/health` and `/api/ops/metrics` include database
pool/latency, worker and scheduler status, failed analysis jobs, and AI request
counts/errors/latency.

Enable Railway PostgreSQL automated backups/PITR where available on the
selected plan, set retention/access controls, and periodically restore into
an isolated database. The repository's manual checksum-verified scripts are
documented in the [backend deployment guide](./backend/README.md#backup-and-restore-scripts);
their synthetic local restore rehearsal is not a production recovery test.
Uploads used by long-running analysis are stored with their PostgreSQL job
records; the app does not currently provide a separate object-storage adapter
or durable local-file archive. Do not rely on a Railway container filesystem
for retained files.

For rollback, redeploy the last known-good Railway deployment and promote the
previous Vercel deployment. Do not automatically downgrade Alembic; use a
reviewed forward migration if the database schema changed. Review job/scheduler
status and database state after rollback.

The provided production URLs currently answer readiness/homepage checks. This
repository change does not create Railway/Vercel projects, configure platform
secrets, enable Railway backup retention, or execute a deployment. Those steps
require access to the project dashboards and an authorized production
approver.
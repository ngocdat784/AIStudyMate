# HardwareAI frontend

The frontend is a Next.js App Router application. The root route contains
hardware analysis workflows; other routes cover dashboard, production,
quality, monitoring, integration, history, and governed reports.

## Local development

Start the backend first if the UI needs live API data. Then, from `frontend/`:

```powershell
npm ci
npm run dev
```

By default, the Next.js `/api/*` rewrite targets `http://127.0.0.1:8000` in
development. To target another backend, set server-side
`BACKEND_INTERNAL_URL` before starting Next.js. Do not expose a private backend
origin or credentials through a `NEXT_PUBLIC_*` setting.

Open `http://localhost:3000`. The public `/help` page contains the in-product
quick start; technical and user manuals are indexed in [`../docs/`](../docs/).

## Validation

```powershell
npm run lint
npm run build
```

These commands validate lint and production compilation/type checks; they do
not replace authenticated browser end-to-end testing or a keyboard/screen
reader audit.

## Vercel

Configure the project root as `frontend`. Set `BACKEND_INTERNAL_URL` for each
Vercel environment: production points at
`https://aistudymate-production.up.railway.app`; previews should point at the
separate Railway staging backend. The rewrite is server-side and keeps browser
API calls same-origin.

See the [Railway/Vercel deployment guide](../README.md#m11-railway-and-vercel-deployment)
for environment variables, CI gates, approval, health checks, and rollback.

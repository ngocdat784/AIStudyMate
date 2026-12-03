# Testing and acceptance report

## Verification snapshot

The following results are the latest recorded local checks for this checkout
as of 2026-12-02:

| Area | Result | Boundary |
| --- | --- | --- |
| Backend regression | `504 passed, 21 skipped, 41 subtests passed` | Includes unit, API/TestClient, integration, security and regression cases; skipped tests are environment-gated. |
| Focused security/Gemini checks | `52 passed, 7 subtests passed` | Covers security hardening tests and hardware analysis/Gemini retry/client behavior. |
| Frontend lint | `npm run lint` passed | Static lint only; not a full accessibility audit. |
| Frontend production build | `npm run build` passed | Build/type-check only; not a full authenticated browser E2E suite. |
| Deployment workflows | Both GitHub Actions YAML files parse | Remote GitHub Actions deployment has not been run from this workspace. |
| Live public smoke check | Railway `/health/ready` and Vercel home returned HTTP 200 | Point-in-time availability only; not an SLA/load test. |
| Backend container smoke check | Dynamic `PORT` healthcheck/readiness passed on port 18081 | Isolated local container; not a Railway production rollout. |
| Backup/restore | Isolated PostgreSQL 18 synthetic sentinel rehearsal passed | Does not validate production backup completeness, restore RTO, or production schema/data. |

## Hardware QA benchmark boundary

The QA evaluator compares parse shape, domain/category classification, sensor
mapping, unit labels, evidence and output-schema validity against labeled
ground truth. It reports sample counts and separates proposed targets from
certification.

At the 2026-12-02 run, the labeled corpus contained one HWiNFO-like CSV case
tagged as both HWiNFO-like telemetry and multi-topic hardware data. Its
observed rates are regression checks, not meaningful population accuracy
estimates. Most requested source families are missing or partial.
Critical-issue detection and unsupported-claim rate are `not_measured` until
reviewed fault cases and claim-level ground truth are added. No KPI target
should be represented as achieved certification based on this fixture.

Run the evaluator from `backend/`:

```powershell
python -m scripts.run_hardware_qa
```

Run targeted analyzer tests:

```powershell
python -m pytest tests/test_hardware_benchmark_acceptance.py tests/test_specialized_hardware_analyzers.py
```

Run backend regressions:

```powershell
python -m pytest -q
```

Run frontend validation from `frontend/`:

```powershell
npm run lint
npm run build
```

## Acceptance gaps

- Build/test success does not prove production-scale concurrent capacity,
  CPU/RAM headroom, database connection safety, or response-time SLA.
- Production PostgreSQL correctness depends on running migrations against a
  disposable or staging database; SQLite tests alone are insufficient.
- No complete browser E2E run has validated every protected flow and every
  role at multiple viewport sizes.
- A successful homepage/readiness request does not verify login, upload,
  analysis, alerts, report approval, outbound email/webhooks, or AI provider
  availability end to end.
- Managed backup retention, encryption policy, and a production-data restore
  drill require platform/operator evidence.
- Supported enterprise source registry entries are not proof of a live
  vendor-specific connector.

## Test evidence locations

- Pytest cases: `backend/tests/`
- Hardware ground truth: `backend/test_data/hardware_intelligence_benchmark.json`
- Latest generated hardware QA result: `backend/test_data/hardware_qa_report.json`
- CI workflow: `.github/workflows/ci.yml`
- Scheduled public checks: `.github/workflows/production-health.yml`
- Security and reliability notes: [operations guide](security-operations.md)

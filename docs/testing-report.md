# Testing and acceptance report

## Verification snapshot

The backend regression results below were rerun locally on 2026-12-07. The
deployment, frontend, container and backup checks retain their 2026-12-02
snapshot and were not rerun for this change.

| Area | Result | Boundary |
| --- | --- | --- |
| Backend regression | `597 passed, 21 skipped, 43 subtests passed` | Full `pytest -q`; skipped tests are environment-gated. |
| M14 routing regression | `11/11` labeled cases matched; `0` false activations | Regression corpus across CPU, GPU, memory, storage, event telemetry, production, quality, mixed inventory and negative cases; not a statistical accuracy certification. |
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

At the 2026-12-07 run, the labeled QA corpus still contains one HWiNFO-like CSV
case tagged as both HWiNFO-like telemetry and multi-topic hardware data; that
case passed its ground-truth checks. Its observed rates are regression checks,
not meaningful population accuracy estimates. The M14 multi-file tests now
also exercise a seven-sheet workbook with event telemetry, duplicate and blank
keys, malformed timestamps, relationship cardinality, and timezone-aware
temporal overlap. These deterministic regression scenarios are not additional
statistical QA samples. Most requested source families are still missing or
partial.
Critical-issue detection and unsupported-claim rate are `not_measured` until
reviewed fault cases and claim-level ground truth are added. No KPI target
should be represented as achieved certification based on this fixture.

The separate M14 routing corpus has 11 hand-labeled regression cases. It now
checks production and quality fields against generic file classifications,
distinguishes firmware status from general device health, and includes mixed
hardware, memory, storage and event-telemetry inputs. All cases match, but the
small corpus is not a statistical routing-accuracy certification.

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
- M14 multi-file event fixture: `backend/test_data/m14_multifile_events.csv`
- Hardware ground truth: `backend/test_data/hardware_intelligence_benchmark.json`
- Latest generated hardware QA result: `backend/test_data/hardware_qa_report.json`
- CI workflow: `.github/workflows/ci.yml`
- Scheduled public checks: `.github/workflows/production-health.yml`
- Security and reliability notes: [operations guide](security-operations.md)

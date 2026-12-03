# M13 Final Acceptance & Project Release

## Decision

**Release status: HOLD — do not publish `HardwareAI v1.0.0`.**

This is the result of the acceptance checks run on 2026-12-02 against the
current checkout. The available evidence is useful for regression, but does
not meet the proposed release criteria. No release tag was created, no
production deployment was started, and no production database was accessed
for backup or restore.

## Verification results

| Gate | Result | Evidence and limits |
| --- | --- | --- |
| Backend regression | Pass | Project virtual environment: 504 passed, 21 skipped, 41 subtests passed. Two dependency deprecation warnings. |
| Frontend lint and production build | Pass | `npm run lint` and `npm run build` both passed. This is not a full browser E2E or accessibility audit. |
| Hardware ground-truth QA | Not certified | 1 of 1 baseline case passed. The generated report has `target_status: not_certified`; critical-issue detection and unsupported-claim rate are not measured. |
| Public availability | Partial pass | Railway `/health/ready` and the Vercel homepage returned HTTP 200. This does not verify login, upload, analysis, alerts, or reports. |
| Authenticated end-to-end journeys | Not verified | No full single-device, multi-file, or monitoring/alert journey was executed against staging or production. |
| AI provider operation | Not verified | `backend/check_gemini.py` was not run; it makes a live provider request and requires configured credentials. Mocked tests do not establish live provider availability. |
| Security and performance acceptance | Not certified | Automated tests pass, but this run did not perform an independent security assessment, production load test, or SLA measurement. |
| Production database recovery | Not verified | No production backup, restore, retention, or recovery-time evidence was accessed. The documented synthetic rehearsal is not production evidence. |
| Deployment and rollback | Not verified | Public endpoints respond, but this run did not execute staging CI/CD, a production rollout, or rollback. |
| Release source state | Not ready | The worktree contains uncommitted changes, and no `v1.0.0` Git tag exists. |

### Hardware QA interpretation

The current benchmark has one CSV case combining HWiNFO-like sensor data and
multiple hardware topics. It does not cover the requested CPU specifications,
GPU benchmarks, RAM datasheets, SMART/NVMe reports, BIOS/UEFI, ACPI/SMBIOS,
PCIe/USB, Redfish/IPMI, Linux hwmon, Windows WMI/CIM, hardware fault logs, or
multi-host configurations. A measured 100% on one case is not evidence that
the proposed population KPIs have been achieved.

The generated evidence is in
[`hardware_qa_report.json`](../backend/test_data/hardware_qa_report.json), and
the benchmark inputs are in
[`hardware_intelligence_benchmark.json`](../backend/test_data/hardware_intelligence_benchmark.json).

## Roadmap acceptance status

This table tracks evidence collected for this M13 run, not the percentage of
code present in the repository.

| Scope | M13 evidence status |
| --- | --- |
| G1–G12 core platform | Backend tests pass; all user journeys and production roles were not revalidated end to end. |
| Hardware standards 1–8 | Not certified across the requested data families; see the benchmark coverage matrix. |
| M1–M7 intelligence and integrations | Implementations and tests exist, but no complete single-file, multi-file, cross-domain, live-AI acceptance journey was run. |
| M8 system integration | Local regression evidence exists; deployed cross-module journey is not verified. |
| M9 quality assurance | Test suite passes; AI accuracy and hallucination targets remain uncertified. |
| M10 security and performance | Automated security/reliability coverage exists; no independent release assessment or production load evidence in this run. |
| M11 production deployment | Public endpoints are reachable; staging, backup/restore, and rollback acceptance are unverified. |
| M12 documentation and UX | Documentation/help delivered; lint/build pass; full accessibility and authenticated E2E acceptance remain open. |
| M13 final release | **Blocked** by the open gates above. |

## Final deliverables status

| Deliverable | M13 status |
| --- | --- |
| Source code | Present; backend tests and frontend build pass, but the release worktree is not clean. |
| Hardware Intelligence Engine | Analyzer and cross-domain code/tests exist; correctness across the requested data families is not certified. |
| Database | Schema/migration code exists; production backup, restore, and recovery evidence are missing. |
| AI Knowledge Base | Repository content exists; source/license governance and complete retrieval acceptance were not verified in this run. |
| Security and governance | Automated coverage passes; full tenant/role acceptance and independent security findings are not certified. |
| Testing and evaluation | Test suite and evaluator exist; ground truth is too small to certify the proposed KPIs. |
| Production environment | Public endpoints respond; staging workflow, managed backup, and rollback are unverified. |
| Project documentation | Guides and in-app help exist; lint/build and Markdown link checks pass, while full accessibility/E2E review remains open. |

## Required before reconsidering v1.0.0

1. Expand reviewed ground-truth data across the required hardware file
   families and fault cases; measure each KPI with an adequate sample and
   retain the generated report.
2. Execute and record the three authorized staging journeys: single-device
   upload through history, multi-file analysis through a combined report, and
   telemetry through alert lifecycle and audit.
3. Validate all relevant roles and tenant/resource boundaries in staging;
   record security findings and resolve all Critical/High issues.
4. Run representative concurrent-load and performance tests, then record
   response-time and resource limits.
5. Verify production migration readiness and the configured backup-retention
   policy; complete an isolated restore and rollback rehearsal with operator
   evidence.
6. Confirm provider configuration and live AI behavior in an authorized
   staging environment without exposing keys or user data.
7. Review and merge the final changes, require passing CI and deployment
   approvals, then create the version tag and release only after every gate is
   accepted.

Until then, describe the deployment as an available application with
incomplete release certification, not as the final production release.

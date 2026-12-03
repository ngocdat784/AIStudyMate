# HardwareAI documentation

This documentation describes the repository and the currently implemented
application; it does not imply that planned integrations or acceptance targets
have already been delivered.

## Find a guide

| Guide | Purpose |
| --- | --- |
| [User guide](user-guide.md) | Sign-in, analysis, evidence, alerts, reports, and access |
| [System architecture and database](architecture-database.md) | Components, data flow, ER diagram, schema ownership |
| [API reference](api.md) | OpenAPI links, auth, endpoint groups, examples, errors |
| [Swagger testing guide](swagger-testing-guide.md) | Step-by-step API testing, sample fields, and safe test order |
| [AI and data standards](ai-and-data.md) | Orchestration, analyzers, evidence, and eight standards areas |
| [Security and operations](security-operations.md) | Configuration, deployment, backup, maintenance, troubleshooting |
| [Testing and acceptance report](testing-report.md) | Executed tests, QA metrics, known verification limits |
| [M13 release readiness](release-readiness.md) | Final acceptance evidence, release blockers, and v1.0.0 gate |

## Related source documentation

- [Backend technical guide](../backend/README.md)
- [Hardware knowledge-base guide](../knowledge_base/README.md)
- [Railway/Vercel deployment guide](../README.md#m11-railway-and-vercel-deployment)
- [Interactive API (Swagger)](https://aistudymate-production.up.railway.app/docs)
- [OpenAPI JSON](https://aistudymate-production.up.railway.app/openapi.json)

The public API documents the currently deployed backend; it can differ from
the current checkout until a release is deployed. The versioned API source of
truth for a checkout is `backend/app/routes/` and its Pydantic request/response
models.

## Product scope and support

HardwareAI currently combines hardware-file analysis with production,
quality, monitoring, reporting, and integration-preview workflows. The
supported live connector is exported CSV/XLSX; ERP, MES, SCADA, PLC, CMMS,
Redfish, and other named systems are not live adapters unless separately
implemented and configured. Refer to the operational readiness notes before
depending on any capability in production.

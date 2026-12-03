# HardwareAI Knowledge Base

This directory contains versioned, structured metadata used by HardwareAI.
It is separate from application source code. Standards documents are not
mirrored here: only source metadata, reviewed aliases, schemas, and taxonomies
are tracked until collection and redistribution permissions are confirmed.

## Structure

- `standards/`: topic landing areas; no specification text is bundled.
- `taxonomies/`: hardware category and relationship definitions.
- `dictionaries/`: canonical attributes, aliases, units, and sensors.
- `identifiers/`: reserved for licensed PCI, USB, and device identifier data.
- `schemas/`: JSON Schemas for normalized hardware and bus records.
- `metadata/`: sources, license review status, and pack versions.

Unknown input columns must remain available as raw attributes. A recognized
alias is a mapping hint, not permission to discard or rewrite its source value.
The analysis response includes a profile with original header names, known
column mappings, unknown headers, inferred categories, and recognized sensors.
The normalized manufacturing record retains raw source values in its
`attributes` map.

The bus/connectivity pack adds original field mappings and structural
signatures for PCI/PCIe, PCIe CEM/M.2, USB, Thunderbolt, SATA, SAS, NVMe,
NVMe-MI, SD, and SDIO. These are identification hints, not conformance checks.
PCI-SIG specification text and PCI/USB vendor-ID datasets are not included;
the PCI-SIG commercial-AI permission restriction is recorded in license
metadata and must be satisfied before collecting or using that text.

Phase 2 workbook analysis separately reports domain-specific validation,
evidence-backed cross-sheet links, timestamped metrics/sensor readings, and
T01–T18 results when expected tests are supplied. A series is available only
with at least two valid timestamped points. These structural checks and scores
must not be interpreted as standards-conformance certification.

The storage reliability foundation maps SMART health counters, endurance
metrics, IOPS, and read/write latency while preserving source values and units.
It catalogs NVMe Base/NVM Command Set/NVMe-MI, ATA/ACS, SCSI/SAS, SMART, SFF,
SNIA, and JEDEC SSD endurance references. Storage quality checks validate
non-negative counters, available-spare percentages, and explicit latency units;
they do not infer missing measurements or certify device health.

The power, thermal, and environmental pack maps contextual telemetry such as
voltage, current, power, energy, temperatures, fan/pump speed, humidity,
efficiency, and power state. Numeric suffixes and row-level units are preserved;
validation checks bounds and unit compatibility without converting values.
ACPI/IPMI/Redfish, PMBus/SMBus/I2C, ATX variants, IEC 62368-1, and 80 PLUS are
detected from structural evidence where available. Detection and declared
measurements do not establish safety compliance or certification.

The monitoring interoperability pack catalogs OpenTelemetry hardware
conventions, Linux hwmon/sysfs, Windows WMI/CIM and performance counters,
LibreHardwareMonitor, HWiNFO, AIDA64, Prometheus, JSON Schema, Arrow/Parquet,
and NVMe health logs. Prometheus exposition and OpenTelemetry metrics JSON are
normalized into records that retain raw metric names, values, units, timestamps,
attributes, labels, and temporality. Canonical mappings are hints only; unknown
metrics remain intact, and no unit conversion or time-series is inferred.
OpenTelemetry hardware conventions are development-stage: retain their schema
URL and track convention releases independently rather than treating them as
stable. Source-profile matches include their evidence and confidence, and
software report profiles are not formal standards. Normalized records are
checked against `schemas/telemetry_record_schema.json`; callers can validate a
supplied JSON instance and schema through
`/api/hardware/telemetry/validate-schema`.
Sensor CSVs map recognized labels to canonical metrics, preserve device names
as record attributes, and normalize units only from explicit unit columns.
Records report unit compatibility without converting numeric values.
Document-level `Host` and parseable `Collected` metadata map to `host.name` and
a document-scoped timestamp; timestamps are not invented for individual
samples. Related standards are reported separately from standards detected
with direct evidence, and neither status establishes compliance.

## Phase 3: Hardware Taxonomy and Semantic Intelligence

`taxonomies/hardware_taxonomy.json` catalogs hardware components, vendors,
architectures, technologies, and interfaces. `dictionaries/attribute_dictionary.json`
defines canonical attributes, while
`dictionaries/semantic_attribute_rules.json` adds contextual alias rules.
The profile resolves a semantic mapping only when the alias, explicit or
value-attached unit dimension, and required hardware context agree. Ambiguous
matches are retained under `unresolved_semantics`; source labels, values, and
units are never rewritten. For example, `Core VID` requires a voltage unit and
CPU-identifying device context, and maps to a reported CPU core voltage rather
than PSU input voltage. DDR transfer rate and memory clock frequency remain
separate; SSD life remaining and percentage used are not interchanged.

Hardware profiles include detected component/vendor/architecture evidence,
observed sensor-to-device relationships, and relevant catalog relationship
candidates. A candidate is explicitly marked as not observed: component
co-occurrence alone does not establish a physical connection or relationship.
System RAM attributes (`memory.system_*`) are kept separate from GPU memory
(`memory.vram_*`); the taxonomy reports GPU memory as its own component.
BIOS and SMBIOS versions have distinct string attributes and are never
numerically averaged.

## Phase 4: Specialized Hardware Analyzers

`backend/app/services/specialized_hardware_analyzers.py` provides deterministic
CPU, GPU, memory, storage, firmware, connectivity, power, thermal, diagnostic,
and performance analyzers. Each module has its own input JSON Schema; all
modules emit the shared `schemas/specialized_hardware_analyzer_output_schema.json`
shape and are returned in `specialized_hardware_analysis` by hardware analysis
responses. XLSX results retain per-sheet analyzer outputs so evidence remains
associated with its source worksheet. Attribute-level evidence retains source
row, column, raw value, and unit. Unit compatibility is reported without
conversion, and screening rules are warnings for review rather than
device-specific limits or compliance claims. Scores remain unassigned without
comparable reference data. Ingestion-only hardware test-suite workbooks are
not executed as real hardware observations. Every result includes an
independently tracked analyzer version and the specialized-analysis
orchestrator version; output schema version 1.1 makes the analyzer version
mandatory. Temperature observations remain separated by CPU, GPU, system
memory, and storage sensor, with device ID, source column, raw value, and
normalized unit retained on each observation. Device-reported warning states
become review findings, not claims that a component has failed. SAS detection
requires SAS-specific fields or an explicit SAS storage-interface value;
generic inventory identifiers and interface columns are not sufficient.
Workbook results expose source-linked evidence IDs and aggregate structured
hardware findings and recommendations. A non-zero NVMe critical-warning
bitfield is retained as a discrete value, not averaged; `NVMe Version` alone
supports NVMe Base detection but does not independently establish a generic
NVMe interface. Explicit `SMART Health Percent` values are reported per device
and are not combined into a cross-device health average or a failure diagnosis.

## Phase 5: Cross-Domain Hardware Intelligence

`backend/app/services/cross_domain_hardware_intelligence.py` combines
source-linked observations from multiple hardware domains. Its bottleneck,
compatibility, root-cause, correlation, dependency, cross-source, and temporal
modules emit evidence references and explicit insufficiency requests. A
single snapshot can produce a labeled hypothesis but never a confirmed
bottleneck. Compatibility checks require explicit paired specifications;
unknown board support, headroom, physical clearances, and manufacturer lists
are not guessed. Correlations are descriptive, not causal. Temporal analysis
uses only explicit per-row timestamps, never the document-scoped `Collected`
metadata. Matching device/host labels across files or worksheets joins records
for review but does not verify physical identity.

## Phase 6: Advanced Reasoning and Knowledge Retrieval

`reasoning/hardware_knowledge_catalog.json` contains original project-authored
diagnostic guidance and a coverage declaration for technical specifications,
attributes, device models, firmware, compatibility, benchmarks, error codes,
and known issues. `backend/app/services/hardware_reasoning_service.py`
retrieves only project-authored records and the existing attribute dictionary.
Each returned hit carries a knowledge ID, source path, version, and license
status. External standards and vendor documents remain catalog metadata only
until their specific retrieval and use rights are verified; PCI-SIG text is
excluded unless written permission is recorded.

Hardware analysis responses expose a six-stage reasoning record:
Understand, Retrieve, Analyze, Correlate, Verify, and Conclude. It separates
input observations, deterministic rule findings, unverified hypotheses,
missing information, and conflicting static values. Conflicts are reported
only when the same explicit host and device label appear in multiple sources.
Evidence IDs are checked against analyzer evidence before the output is
returned. Confidence is evidence-based and explicitly not a calibrated
probability.

The current knowledge pack has no vendor-specific device-model, firmware, or
error-code corpus. Those queries must report the gap rather than invent a
specification or decode an unknown code. SSD write-throughput guidance is a
project-authored diagnostic hypothesis, not a device-specific diagnosis.
Benchmark comparisons require recorded, comparable test conditions; no
external benchmark results or standard text are bundled.

## Phase 7: Benchmarking, Monitoring, and Hardware Intelligence

`backend/app/services/advanced_hardware_intelligence.py` adds deterministic
benchmark comparison, regression screening, directional forecasts, explicit
health indicators, multi-device comparison, diagnostics, and evidence-linked
recommendations to dataframe and workbook analysis responses. Benchmark
comparisons require matching declared benchmark, workload, version, conditions,
and score units. Regression screening requires at least six timestamped
observations and a documented 10% median shift between the first and second
half; it is not a hardware failure limit. Directional forecasts require at
least five timestamps and do not estimate failure probability.

Health scores are per-indicator summaries of explicit 0–100 health/life/spare
values. Indicators with different meanings are not combined, and the result is
not a comprehensive device-health certification. Existing hardware trend
analysis and monitoring alert lifecycle remain the continuous monitoring and
human feedback foundations.

Validated feedback is accepted only when a reviewer and known evidence IDs are
present. Five or more reviewed examples make a curation candidate available;
this feature does not automatically train a model or change analysis rules.
Missing timestamps, incompatible units, unverified benchmark conditions, and
unvalidated feedback remain explicit limitations.

## Phase 8: Enterprise Integration Foundation

`integrations/enterprise_source_registry.json` catalogues ERP, MES, SCADA, PLC,
CMMS, monitoring, and hardware-management data surfaces. The authenticated
`POST /api/integrations/enterprise/preview` endpoint accepts exported CSV/XLSX
files and records the selected source system, plant scope, file hash, row
identity, and original values. It classifies each row as IT hardware, OT
equipment, mixed, or unclassified using explicit row-level evidence. IT rows
use the existing hardware taxonomy and specialized analyzers; OT rows retain
telemetry, maintenance, and alarm observations without claiming process limits
or diagnosing failures. `taxonomies/ot_equipment_taxonomy.json` defines the
project-authored OT component vocabulary and evidence-gated relationships.

The endpoint is a read-only file-export preview: it does not persist imported
source rows and does not connect to live ERP/MES/SCADA/PLC/CMMS or monitoring
systems. Live adapters, PLC commands, writes, and remote configuration remain
disabled until a specific transport, authentication model, and deployment
scope are selected and implemented.

## M8: System Integration and Architecture Contract

The authenticated `POST /api/hardware/analyze` response now includes an
`analysis_context` validated against
`schemas/hardware_analysis_context_schema.json`. It links a run ID and
orchestrator version to the uploaded filename, SHA-256, byte size, detected
format, available parser counts, executed analysis stages, analyzer versions,
AI status, and evidence-reference count. The saved `AnalysisHistory` record
uses the same source hash and orchestrator version; the API returns its
`analysis_history_id` for lookup through `/api/history/{id}`. The existing
frontend displays the run and shortened source hash and links to history.

The upload endpoint continues to use the existing authentication/RBAC
dependencies and request-ID middleware. Unexpected internal errors are logged
server-side and returned without exposing exception details; clients can use
the `X-Request-ID` header for support. Existing route-specific validation
errors remain explicit. This is an additive contract for this hardware upload
flow, not a claim that every legacy API has been migrated to one universal
response envelope or that all database schemas have undergone migration.

## Hardware Intelligence Benchmark

`backend/test_data/hardware_intelligence_benchmark.json` records the proposed
acceptance targets and a labeled HWiNFO-like CSV baseline. From `backend/`, run:

```powershell
python -m pytest tests/test_hardware_benchmark_acceptance.py tests/test_specialized_hardware_analyzers.py
```

These regressions verify parsing, multi-topic classification, six sensor
mappings and units, metadata, source evidence, telemetry schema validity, and
analyzer versions. Run the evaluator to produce a machine-readable QA report:

```powershell
python -m scripts.run_hardware_qa
```

It writes `backend/test_data/hardware_qa_report.json`; use `--output` or
`--suite` to select other paths. Run the complete backend regression suite
from `backend/` with `python -m pytest -q`; it includes unit, API, integration,
security-hardening, and end-to-end TestClient scenarios.

The current labeled corpus has one HWiNFO-like CSV baseline. Its observed
ratios are regression measurements, not certified accuracy estimates. The
coverage matrix marks the other requested source families as missing or
partial; critical-fault detection and hallucination rate remain unmeasured
until reviewed ground-truth fault cases and claim annotations are added.

## M9: Quality Assurance and Comprehensive Testing

`backend/app/services/hardware_qa_evaluator.py` compares each benchmark case
with its expected parse shape, domain/categories, sensor mappings, units,
source evidence, and schema validation. It reports numerator/denominator and
observed rate overall and by dataset/hardware group. Failed case execution is
kept in metric denominators instead of being silently dropped. Metrics without
ground-truth labels report `not_measured`; the report always keeps proposed
targets separate from certification status.

The pytest suite covers service and analyzer behavior, parser formats,
cross-module and API flows, RBAC/security checks, history/provenance, and
frontend build-time validation. PostgreSQL-specific tests require an explicitly
configured PostgreSQL test database; SQLite test runs do not establish live
PostgreSQL schema compatibility. Load testing with representative concurrent
users and broader multi-format AI-accuracy claims remain acceptance work.

## Updating

Review `metadata/sources.json` and `metadata/licenses.json` before adding
external data. Record source version, retrieval date, permitted use, and
redistribution status. Never treat public availability as permission to use
content for model training.

# AI architecture and hardware data standards

## Analysis pipeline

Hardware file processing follows a staged, evidence-first path:

1. **Understand:** identify input format, likely hardware domain, and user
   question.
2. **Parse and normalize:** extract tables/records while retaining original
   names, values, units, and provenance.
3. **Retrieve:** use the project-owned knowledge pack when relevant. External
   specifications are not bundled as searchable text unless use rights are
   reviewed and recorded.
4. **Analyze:** run deterministic validation and specialized domain analyzers.
5. **Correlate and verify:** check evidence references, device/context
   compatibility, conflicts, timestamps, and missing inputs.
6. **Conclude:** emit findings, hypotheses, limitations, and recommendations.

The route/orchestrator and analyzers are Python modules, not separate trained
models. LLM output is optional and is not the source of deterministic KPI,
unit, range, or benchmark calculations. Gemini requests are audited when
enabled; timeout/retry and failure behavior are documented in the backend
guide.

### Interpretation rules

- Keep reported data distinct from calculated metrics, model interpretation,
  hypothesis, and missing evidence.
- A mapping alias is not enough by itself: unit dimension and hardware/device
  context may be necessary. Preserve ambiguous values instead of forcing a
  canonical mapping.
- Evidence IDs and source row/column/value should be used to trace important
  claims to the input.
- Correlation is descriptive, not proof of cause. A single time snapshot
  cannot confirm a bottleneck or thermal throttling.
- Confidence is evidence-based and is not a calibrated probability.
- A standards/source profile indicates structural clues, not conformance or
  safety certification.
- If an AI provider is unavailable, the response may contain deterministic
  output with an unavailable/not-requested AI status.

## Mandatory result reliability contract

Persisted analysis results receive an `analysis_contract` envelope. Its
`execution_status` describes whether analysis ran; `insufficient_data` is not
an execution failure. The envelope records the canonical `analysis_type`,
algorithm/rule versions when available, evidence availability, and the
reproducibility limits. History `analysis_type` is taken from
the declared analysis operation so the history index and stored
`result_data.analysis_type` agree.

The following rules apply to analysis and reporting:

1. Missing, unknown, invalid, not-measured, and not-applicable values remain
   distinct; missing data is not imputed without an explicit method.
2. A detected field, component, or standard is not proof of compliance,
   compatibility, or certification.
3. Correlation and co-occurrence may support a hypothesis, not a causal claim.
4. Findings should include source-linked evidence; if none exists, the output
   must say that evidence is unavailable rather than invent a reference.
5. Unit conversions retain raw value/unit, normalized value/unit, method, and
   conversion-rule ID/version.
6. Analyzer contracts state required inputs, prerequisites, outputs,
   limitations, and error behavior. Invalid contracts raise an error;
   unmet data prerequisites return `insufficient_data`.
7. Analyzer, algorithm, and rule versions are persisted when known.
   Replaying an old result also requires the matching source, code, and
   knowledge-base versions to be archived.
8. Deterministic KPI, statistics, threshold checks, and unit conversions are
   calculated in Python; AI may interpret but does not replace those
   calculations.
9. `insufficient_data`, `not_evaluated`, and execution failure remain
   different states.
10. Tests passing or an analyzer running does not establish accuracy. Accuracy
    claims require reviewed ground truth and a documented evaluation.

Standard detections carry `claim_type: detected_signal` and
`compliance_status: not_assessed`. Specialized analyzer outputs expose their
input/output schemas, prerequisites, limitations, error behavior, analyzer
version, and rule version. Time-series and benchmark conclusions remain
`insufficient_data` until the corresponding observations and comparable
conditions are supplied; inventory values are not synthesized into them.

## Specialized hardware analyzers

The analyzer package includes CPU, GPU, memory, storage, firmware,
connectivity, power, thermal, diagnostic, and performance modules. Each
emits the shared analyzer result schema plus analyzer version and evidence.
Limits are screening rules unless a source, model-specific specification, and
conditions have been verified.

### File profiling, capability registry, and routing

Hardware file uploads are profiled before the specialized analyzer runs.
`file_profile` reports format/size, table and sheet structure, original
headers, inferred value types, dataset classifications, temporal fields,
units, quality counts, and unresolved fields. File names are metadata only;
they are not sufficient evidence for domain classification. The result is
validated against `schemas/file_profiling_result_schema.json` (Draft 2020-12).

`analysis_routing` records each registered specialized analyzer decision:
`selected`, `insufficient_data`, `not_applicable`, or `blocked`, including
matched/missing fields, version, and reason. Routing is deterministic Python
logic; AI is not used to select an analyzer. The current registry covers the
CPU, GPU, memory, storage, firmware, connectivity, power, thermal, diagnostic,
and performance analyzers.

The `custom_prompt` field can request those supported domains (for example,
"analyze GPU temperature"); the request selects matching analyzer IDs only
when their contracts and profiled data permit execution. Missing requested
data stays `insufficient_data`; it does not trigger a fallback guess. The
prompt is also passed to the optional AI explanation with the profile and
routing decisions in its evidence context. This does not turn an unsupported
request into a deterministic analysis capability.

Cross-domain reasoning includes compatibility, bottleneck, root-cause,
correlation, dependency, multi-file, and temporal analyses. It reports
insufficient evidence where required, and does not infer a physical link or
device identity from co-occurrence alone.

### Hardware knowledge graph and reasoning

The cross-domain result includes `modules.knowledge_graph`. Nodes are typed
hardware entities; edges from explicit source relationships are marked
`observed`. Taxonomy-derived relationships remain
`catalog_candidate_not_observed`, and must not be read as installed topology,
support, compatibility, or certification.

`modules.reasoning` combines evidence-linked compatibility checks, conflicting
source values, and analyzer hypotheses. Findings are ranked for review, not
for diagnosis. Structured recommendations carry source evidence IDs and use
`confidence.score: null` until a calibrated method exists. Actions ask for
verification; they do not declare a component failed.
When paired specifications are available, the graph records an
`compatible_with` assessed edge with the deterministic check status and
evidence. It does not create an observed `connected_to` edge from that check.

### Hardware telemetry and temporal contract

`hardware_telemetry` is a separate dataset type. It is not a production dataset
for `/api/hardware/trends`, and it is not a Monitoring Dataset. Create it using
`/api/hardware/telemetry/datasets`; ingestion preserves `observed_at` and
server-assigned `ingested_at`, source timezone, raw/normalized units,
conversion-rule metadata, and one of `valid`, `unknown`, `invalid`,
`not_measured`, or `not_applicable`.

Timezone offsets are mandatory on each observation timestamp. Dataset timezone
is retained as context while timestamps are ordered in UTC. The temporal
analyzer reports duplicates, conflicting duplicate groups, out-of-order
records, arrivals beyond the configured lateness allowance, unit inconsistencies,
and missing sampling slots when an interval was declared. Conflicting readings
are excluded from time-series aggregates; exact duplicates are counted and
collapsed. Missing data is never converted to zero. Trend direction is
descriptive and no forecast or threshold alert is produced without a governed
baseline/rule.

### AI responsibilities and evaluation

The responsibilities remain separate:

- **AI explanation:** optional natural-language interpretation of Python
  results and evidence.
- **Reasoning:** deterministic Python aggregation, conflict checks, and
  evidence validation.
- **Recommendations:** structured evidence-bound review actions; thresholds
  and fault causes are not invented.
- **Reports:** the report service renders provided analysis; rendering is not
  an additional analysis or validation step.

The QA benchmark reports per-case mapping, unit, evidence, and schema results.
For labeled binary tasks it also reports the confusion matrix, precision,
recall, F1, false-positive rate, and false-negative rate. The included SAS
positive/negative cases are regression examples only; this deliberately small
suite is not a certification dataset. Expand reviewed ground truth per
analyzer and device family before publishing accuracy claims.

## Eight standards/data areas

| Area | Knowledge-pack landing page | Current scope |
| --- | --- | --- |
| CPU and processor | [`cpu/`](../knowledge_base/standards/cpu/README.md) | Processor identity, architecture, frequency, cache, power and thermal observations |
| GPU and graphics | [`gpu/`](../knowledge_base/standards/gpu/README.md) | GPU identity, memory, clock, utilization, power, thermal and benchmark fields |
| Memory | [`memory/`](../knowledge_base/standards/memory/README.md) | DDR generation, capacity, rate, timing, voltage and ECC indicators |
| Storage | [`storage/`](../knowledge_base/standards/storage/README.md) | SMART/NVMe health, endurance, wear, I/O and latency observations |
| System firmware | [`system_firmware/`](../knowledge_base/standards/system_firmware/README.md) | BIOS/UEFI, firmware and system inventory structures |
| Bus and connectivity | [`bus_connectivity/`](../knowledge_base/standards/bus_connectivity/README.md) | PCIe, USB, SATA/SAS, NVMe and interface-signature hints |
| Power and thermal | [`power_thermal/`](../knowledge_base/standards/power_thermal/README.md) | Voltage/current/power, temperature, fan/pump and environment metrics |
| Monitoring interoperability | [`monitoring/`](../knowledge_base/standards/monitoring/README.md) | HWiNFO/AIDA64-like exports, hwmon/WMI, Prometheus/OpenMetrics and telemetry records |

These are knowledge-pack categories, not a claim that every corresponding
external specification is included or that every telemetry source is supported
for every file format.

## Taxonomy, units, and source licensing

- Canonical attributes: `knowledge_base/dictionaries/attribute_dictionary.json`
- Aliases: `column_aliases.json`
- Context-aware mapping: `semantic_attribute_rules.json`
- Units: `unit_dictionary.json`
- Hardware relationships and taxonomy:
  `knowledge_base/taxonomies/`
- Telemetry and analyzer contracts: `knowledge_base/schemas/`
- Source/license status and versions: `knowledge_base/metadata/`

Unknown columns remain available as raw attributes. Hardware profiles expose
`column_semantics` with the canonical field, entity, semantic data type,
mapping confidence, method, unit, and review requirement. Confidence describes
mapping evidence; it is not a probability that hardware is faulty.
Per-row conversions are available in
`hardware_profile.measurement_normalizations`; the same quality report is
also exposed as top-level `hardware_data_quality` in hardware analysis results.
Measurement records include `conversion_method`, `conversion_rule_id`, and
`conversion_rule_version` in addition to the original and normalized values.

The hardware data-quality report checks completeness, measurement validity,
cross-field consistency, device-identifier uniqueness, optional Plant
references, and explicit observation timestamps. `null`, `not_applicable`,
`unknown`, `invalid`, `not_measured`, and numeric zero remain distinct states.
Plant references are marked `not_evaluated` unless valid reference context is
provided. BIOS/firmware dates are not treated as observation timestamps.

Measurement normalization requires a recognized, explicit source unit and a
known conversion rule. Canonical values are emitted alongside the original
value and unit; incompatible or unsupported units are reported and are not
silently converted. Version strings such as BIOS and SMBIOS versions remain
categorical strings and are never averaged.

Do not interpret identifiers or standards detection as compatibility
verification. Check source licensing metadata before collecting, embedding, or
redistributing external material; PCI-SIG text is explicitly excluded from the
current pack unless commercial AI use permission is documented.

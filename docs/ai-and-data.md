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

## Specialized hardware analyzers

The analyzer package includes CPU, GPU, memory, storage, firmware,
connectivity, power, thermal, diagnostic, and performance modules. Each
emits the shared analyzer result schema plus analyzer version and evidence.
Limits are screening rules unless a source, model-specific specification, and
conditions have been verified.

Cross-domain reasoning includes compatibility, bottleneck, root-cause,
correlation, dependency, multi-file, and temporal analyses. It reports
insufficient evidence where required, and does not infer a physical link or
device identity from co-occurrence alone.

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

Unknown columns remain available as raw attributes. Unit compatibility may be
reported without converting a numeric value. Do not interpret identifiers or
standards detection as compatibility verification. Check source licensing
metadata before collecting, embedding, or redistributing external material;
PCI-SIG text is explicitly excluded from the current pack unless commercial AI
use permission is documented.

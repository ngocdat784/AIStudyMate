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

## Updating

Review `metadata/sources.json` and `metadata/licenses.json` before adding
external data. Record source version, retrieval date, permitted use, and
redistribution status. Never treat public availability as permission to use
content for model training.

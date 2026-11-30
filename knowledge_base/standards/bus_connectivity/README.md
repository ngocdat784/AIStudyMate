# Bus, interface, and connectivity foundation

This pack catalogs PCI/PCIe, PCIe CEM, PCIe M.2, USB 2.0/3.x/USB4,
Thunderbolt, SATA, SAS, NVMe, NVMe-MI, SD, and SDIO. It provides original
column aliases, hardware attribute names, taxonomy relationships, and
structural workbook signatures. Phase 2 analysis also validates explicitly
mapped identifiers, PCI addresses, link widths, namespace counts, and
protocol/version markers; it relates sheets only when matching identifiers or
declared compatibility provide evidence. Timestamped series require at least
two valid observations. These checks do not establish protocol conformance or
interpret every device capability.

Workbooks with an `Expected_Detection` sheet receive a T01–T18 report.
Each criterion reflects observable workbook evidence, not a standards
certification. A domain quality score is limited to the listed structural
checks; it does not represent overall hardware correctness.

Official source pages and review status are recorded in
`../../metadata/sources.json` and `../../metadata/licenses.json`. Specification
documents are not copied into this repository. In particular, PCI-SIG
specification text must not be collected, redistributed, or used for commercial
AI development without the written permission required by project policy.

PCI and USB identifier databases are separate from these structural mappings.
No vendor/device identifier dataset is bundled; add one only after verifying
its source, version, license, permitted commercial use, and redistribution
terms.

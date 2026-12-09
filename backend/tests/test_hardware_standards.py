import unittest

import pandas as pd

from app.services.hardware_ai_service import _build_ai_context
from app.services.hardware_standards import (
    detect_hardware_standards,
    get_hardware_standards_pack,
)
from app.services.analysis_readiness_service import classify_analysis_dataset
from app.services.hardware_knowledge_base import (
    normalize_unit_label,
    profile_hardware_dataframe,
)
from app.services.manufacturing_data_foundation import (
    normalize_manufacturing_dataframe,
)


class HardwareStandardsTests(unittest.TestCase):
    def test_sas_requires_specific_headers_or_sas_interface_values(self):
        generic_inventory = detect_hardware_standards(
            pd.DataFrame({
                "Device ID": ["HW-001", "HW-002"],
                "Storage Interface": ["NVMe", "SATA III"],
            })
        )
        sas_interface = detect_hardware_standards(
            pd.DataFrame({
                "Device ID": ["HW-003"],
                "Storage Interface": ["Serial Attached SCSI"],
            })
        )

        self.assertNotIn("SAS", generic_inventory["detected_ids"])
        self.assertIn("SAS", sas_interface["detected_ids"])
        sas_result = next(
            item
            for item in sas_interface["detected_standards"]
            if item["id"] == "SAS"
        )
        self.assertTrue(sas_result["evidence_validated"])
        self.assertEqual(
            sas_result["evidence"][0]["matched_values"],
            ["Serial Attached SCSI"],
        )

    def test_p0_pack_contains_all_requested_standards(self):
        pack = get_hardware_standards_pack()

        self.assertEqual(pack["pack_id"], "hardware-standards-p0")
        self.assertEqual(pack["priority"], "P0")
        ids = {item["id"] for item in pack["standards"]}
        self.assertEqual(len(ids), len(pack["standards"]))
        self.assertEqual(
            ids,
            {
                "SMBIOS",
                "DMI",
                "UEFI",
                "ACPI",
                "CIM",
                "REDFISH",
                "IPMI",
                "UEFI_PI",
                "PCI",
                "PCIE",
                "PCIE_CEM",
                "PCIE_M2",
                "USB",
                "THUNDERBOLT",
                "SATA",
                "SAS",
                "NVME",
                "NVME_BASE",
                "NVME_NVM_COMMAND_SET",
                "NVME_MI",
                "ATA_ACS",
                "SCSI",
                "SMART",
                "SFF",
                "SNIA",
                "JEDEC_SSD_ENDURANCE",
                "SD",
                "SDIO",
                "INTEL64_IA32",
                "INTEL_OPT",
                "AMD64",
                "AMD_PPR",
                "ACPI_CPU",
                "CPUID",
                "ARM_ARCH",
                "RISCV",
                "SPEC_CPU",
                "GPU",
                "VULKAN",
                "DIRECTX",
                "OPENGL",
                "OPENCL",
                "CUDA",
                "ROCM",
                "ONEAPI",
                "SPIRV",
                "DISPLAYPORT",
                "HDMI",
                "DDR4",
                "DDR5",
                "DDR6",
                "LPDDR",
                "GDDR",
                "HBM",
                "SPD",
                "XMP",
                "EXPO",
                "ACPI_THERMAL",
                "IPMI_SENSOR_DATA",
                "REDFISH_THERMAL",
                "PMBUS",
                "SMBUS",
                "I2C",
                "IEC_62368_1",
                "80_PLUS",
                "ATX",
                "ATX12VO",
                "ATX3",
                "OTEL_HARDWARE",
                "LINUX_HWMON",
                "LINUX_SYSFS",
                "WINDOWS_WMI_CIM",
                "WINDOWS_PERF_COUNTERS",
                "LIBREHARDWAREMONITOR",
                "HWINFO_REPORT",
                "AIDA64_REPORT",
                "PROMETHEUS",
                "JSON_SCHEMA",
                "ARROW_PARQUET",
                "NVME_HEALTH_LOG",
            },
        )
        self.assertTrue(
            all(item["source"]["url"].startswith("https://") for item in pack["standards"])
        )
        otel = next(
            item for item in pack["standards"]
            if item["id"] == "OTEL_HARDWARE"
        )
        self.assertEqual(otel["maturity"], "development")
        self.assertTrue(otel["version_policy"])
        self.assertEqual(
            next(
                item for item in pack["standards"]
                if item["id"] == "HWINFO_REPORT"
            )["kind"],
            "software_report_profile",
        )
        pci_source = next(
            item for item in pack["license_review"]["sources"]
            if item["source_id"] == "pcisig_specifications"
        )
        self.assertEqual(
            pci_source["ai_training"],
            "prohibited_without_written_permission",
        )

    def test_detects_bus_standards_from_protocol_specific_headers(self):
        examples = {
            "PCI": {"PCI Vendor ID": ["0x8086"], "PCI Device ID": ["0x1234"]},
            "PCIE": {
                "PCIe Generation": ["Gen 4"],
                "PCIe Link Speed": ["16 GT/s"],
                "PCIe Lane Width": [16],
            },
            "PCIE_CEM": {
                "PCIe CEM Revision": ["5.0"],
                "PCIe Card Length (mm)": [312],
                "PCIe Edge Connector": ["x16"],
            },
            "PCIE_M2": {
                "M.2 Key": ["M"],
                "M.2 Form Factor": ["2280"],
                "M.2 Protocol": ["NVMe"],
            },
            "USB": {
                "USB Version": ["USB 2.0", "USB 3.2", "USB4"],
                "USB Vendor ID": ["0x1234"],
                "USB Product ID": ["0x5678"],
                "USB Device Class": ["08"],
                "USB Speed": ["5 Gbps"],
            },
            "THUNDERBOLT": {
                "Thunderbolt Generation": ["4"],
                "Thunderbolt Controller": ["controller-1"],
                "Thunderbolt Port": ["1"],
                "Thunderbolt Bandwidth": ["40 Gbps"],
            },
            "SATA": {
                "SATA Revision": ["3.0"],
                "SATA Port": ["0"],
                "SATA Link Speed": ["6 Gb/s"],
                "SATA Device Model": ["Drive A"],
            },
            "SAS": {
                "SAS Address": ["5000c50012345678"],
                "SAS Port": ["0"],
                "SAS PHY": ["1"],
                "SAS Link Rate": ["12 Gb/s"],
                "SAS Expander": ["expander-1"],
            },
            "NVME": {
                "NVMe Controller ID": ["1"],
                "NVMe Namespace ID": ["1"],
                "NVMe NQN": ["nqn.example"],
                "NVMe Firmware Revision": ["1.0"],
                "NVMe Version": ["2.0"],
                "NVMe Model": ["Drive A"],
                "NVMe Serial Number": ["serial-1"],
                "NVMe SMART Log": ["log-1"],
            },
            "NVME_MI": {
                "NVMe-MI Endpoint": ["endpoint-1"],
                "NVMe-MI Version": ["1.2"],
                "NVMe-MI Transport": ["MCTP"],
                "NVMe-MI MCTP Endpoint ID": ["1"],
            },
            "SD": {
                "SD Card Type": ["SDXC"],
                "SD Bus Width": [4],
                "SD Speed Class": ["U3"],
                "SD CID": ["cid"],
                "SD CSD": ["csd"],
            },
            "SDIO": {
                "SDIO Function Number": [1],
                "SDIO Function Count": [2],
                "SDIO Bus Width": [4],
                "SDIO Interface": ["SDIO"],
            },
        }

        for expected_id, columns in examples.items():
            with self.subTest(standard=expected_id):
                row_count = max(len(values) for values in columns.values())
                dataframe = pd.DataFrame({
                    column: (values * row_count)[:row_count]
                    for column, values in columns.items()
                })
                result = detect_hardware_standards(
                    dataframe,
                    structural_only=True,
                )
                expected_ids = {expected_id}
                if expected_id == "NVME":
                    expected_ids.add("NVME_BASE")
                self.assertEqual(set(result["detected_ids"]), expected_ids)
                profile = profile_hardware_dataframe(dataframe)
                self.assertEqual(profile["unknown_fields"], [])

        usb_result = detect_hardware_standards(
            pd.DataFrame({"USB Version": ["USB 2.0", "USB 3.2", "USB4"]}),
            structural_only=True,
        )
        usb_evidence = usb_result["detected_standards"][0]["evidence"][0]
        self.assertEqual(
            set(usb_evidence["matched_values"]),
            {"USB 2.0", "USB 3.2", "USB4"},
        )

    def test_detects_monitoring_interoperability_from_structural_evidence(self):
        examples = {
            "OTEL_HARDWARE": {
                "Metric Name": ["hw.cpu.utilization"],
                "Metric Type": ["gauge"],
                "Resource Attributes": [{"host.name": "node-a"}],
                "Scope Name": ["system-metrics"],
            },
            "LINUX_HWMON": {
                "temp1_input": [42000],
                "fan1_input": [1200],
            },
            "WINDOWS_WMI_CIM": {
                "Namespace": ["root\\cimv2"],
                "Class": ["Win32_Processor"],
                "Name": ["CPU"],
            },
            "WINDOWS_PERF_COUNTERS": {
                "Counter Path": [r"\Processor(_Total)\% Processor Time"],
                "Value": [35.5],
            },
            "LIBREHARDWAREMONITOR": {
                "Hardware": ["CPU"],
                "Identifier": ["/amdcpu/0"],
                "Sensor Type": ["Temperature"],
            },
            "PROMETHEUS": {
                "Metric Name": ["hw_cpu_utilization"],
                "Metric Type": ["gauge"],
                "Labels": [{"cpu": "0"}],
                "Value": [72.5],
            },
            "JSON_SCHEMA": {
                "$schema": [
                    "https://json-schema.org/draft/2020-12/schema",
                ],
            },
            "NVME_HEALTH_LOG": {
                "Available Spare": [100],
                "Percentage Used": [2],
                "Power On Hours": [100],
            },
        }

        for expected_id, columns in examples.items():
            with self.subTest(standard=expected_id):
                result = detect_hardware_standards(
                    pd.DataFrame(columns),
                    structural_only=True,
                )
                self.assertIn(expected_id, result["detected_ids"])

        report = detect_hardware_standards(
            pd.DataFrame({
                "Sensor Name": ["CPU temperature"],
                "Current": ["42 C"],
                "Minimum": ["40 C"],
                "Maximum": ["70 C"],
                "Average": ["55 C"],
            }),
            text="HWiNFO report",
            structural_only=True,
        )
        hwinfo = next(
            item for item in report["detected_standards"]
            if item["id"] == "HWINFO_REPORT"
        )
        self.assertFalse(hwinfo["deeply_analyzed"])
        filename_only = detect_hardware_standards(text="HWiNFO report")
        filename_profile = next(
            item for item in filename_only["detected_standards"]
            if item["id"] == "HWINFO_REPORT"
        )
        self.assertFalse(filename_profile["evidence_validated"])
        self.assertFalse(filename_profile["deeply_analyzed"])

    def test_detects_cpu_processor_architecture_fields(self):
        dataframe = pd.DataFrame({
            "Architecture": ["x86-64"],
            "Microarchitecture": ["Zen 4"],
            "Cores": [16],
            "Threads": [32],
            "Cache L1": ["1 MB"],
            "Cache L2": ["16 MB"],
            "Cache L3": ["64 MB"],
            "Instruction Set": ["AVX2"],
            "Base Frequency": ["3.7 GHz"],
            "Boost Frequency": ["5.7 GHz"],
            "TDP": ["170 W"],
            "Package Power": ["185 W"],
            "Thermal Limit": ["95 C"],
            "NUMA Nodes": [2],
            "Virtualization": ["AMD-V"],
            "CPUID Vendor": ["AuthenticAMD"],
            "CPUID Family": [25],
            "CPUID Model": [97],
            "CPUID Stepping": [2],
            "CPUID Features": ["AVX2,SSE4.2"],
        })
        result = detect_hardware_standards(
            dataframe,
            text="CPU_AMD64",
            structural_only=True,
        )
        detected = set(result["detected_ids"])
        self.assertTrue({"AMD64", "CPUID"} <= detected)
        profile = profile_hardware_dataframe(dataframe)
        self.assertEqual(profile["unknown_fields"], [])

    def test_detects_power_thermal_standards_from_structural_evidence(self):
        examples = (
            (
                "PMBUS",
                pd.DataFrame({
                    "PMBus Command": ["READ_VOUT"],
                    "Output Voltage": ["12 V"],
                    "Output Current": ["4 A"],
                }),
                (),
            ),
            (
                "SMBUS",
                pd.DataFrame({
                    "SMBus Address": ["0x40"],
                    "SMBus Command": ["READ_WORD"],
                    "SMBus Protocol": ["word"],
                }),
                (),
            ),
            (
                "I2C",
                pd.DataFrame({
                    "I2C Address": ["0x48"],
                    "I2C Register": ["0x00"],
                    "I2C Bus Speed": ["400 kHz"],
                }),
                (),
            ),
            (
                "ACPI_THERMAL",
                pd.DataFrame({
                    "Object Type": ["ThermalZone"],
                    "Thermal Zone": ["TZ00"],
                    "Temperature": ["45 C"],
                }),
                (),
            ),
            (
                "REDFISH_THERMAL",
                pd.DataFrame({
                    "Resource URI": ["/redfish/v1/Chassis/1/Thermal"],
                    "Resource Type": ["Thermal"],
                    "Reading Type": ["Temperature"],
                    "Reading": [45],
                    "Reading Units": ["Celsius"],
                }),
                (),
            ),
            (
                "IPMI_SENSOR_DATA",
                pd.DataFrame({
                    "Sensor Number": ["0x01"],
                    "Sensor Type": ["Temperature"],
                    "Reading Value": ["45 C"],
                    "Unit": ["Celsius"],
                }),
                (),
            ),
            (
                "IEC_62368_1",
                pd.DataFrame({
                    "Safety Standard": ["IEC 62368-1"],
                    "Safety Class": ["Class I"],
                }),
                (),
            ),
            (
                "80_PLUS",
                pd.DataFrame({
                    "80 PLUS Tier": ["Gold"],
                    "Certification Reference": ["sample-reference"],
                }),
                (),
            ),
            (
                "ATX3",
                pd.DataFrame({
                    "Power Excursion": ["200%"],
                    "GPU Power Connector": ["12V-2x6"],
                }),
                ("ATX 3.x PSU",),
            ),
        )

        for expected_id, dataframe, context in examples:
            with self.subTest(standard=expected_id):
                result = detect_hardware_standards(
                    dataframe,
                    text=context,
                    structural_only=True,
                )
                self.assertIn(expected_id, result["detected_ids"])
                standard = next(
                    item
                    for item in result["detected_standards"]
                    if item["id"] == expected_id
                )
                self.assertTrue(standard["evidence_validated"])

    def test_usb_c_connector_does_not_imply_thunderbolt(self):
        result = detect_hardware_standards(
            pd.DataFrame({"Connector Type": ["USB-C"]}),
            text="USB-C connector inventory",
            structural_only=True,
        )

        self.assertNotIn("THUNDERBOLT", result["detected_ids"])

    def test_detects_gpu_graphics_ecosystems_separately(self):
        dataframe = pd.DataFrame({
            "GPU Architecture": ["Ada Lovelace"],
            "Compute Units": [142],
            "Shader Cores": [18176],
            "CUDA Cores": [18176],
            "Tensor Cores": [568],
            "RT Cores": [142],
            "VRAM Capacity": ["24 GB"],
            "Memory Bandwidth": ["960 GB/s"],
            "Memory Bus Width": ["384-bit"],
            "GPU Clock": ["2520 MHz"],
            "Power Limit": ["450 W"],
            "GPU Utilization": [72],
            "GPU Temperature": ["67 C"],
            "Ray Tracing Support": ["yes"],
            "Vulkan Version": ["1.3"],
            "DirectX Version": ["12"],
            "CUDA Version": ["12.4"],
            "ROCm Version": ["Unknown"],
        })
        result = detect_hardware_standards(
            dataframe,
            text="GPU_CUDA_Vulkan",
            structural_only=True,
        )
        detected = set(result["detected_ids"])
        self.assertTrue({"GPU", "VULKAN", "CUDA"} <= detected)
        self.assertNotIn("ROCM", detected)
        profile = profile_hardware_dataframe(dataframe)
        self.assertEqual(profile["unknown_fields"], [])

    def test_detects_memory_types_and_keeps_mhz_separate_from_mts(self):
        dataframe = pd.DataFrame({
            "Memory Type": ["DDR5"],
            "Capacity": ["32 GB"],
            "Module Count": [2],
            "Data Rate": ["6400 MT/s"],
            "Frequency": ["3200 MHz"],
            "CAS Latency": [32],
            "Timings": ["32-39-39-102"],
            "Voltage": ["1.1 V"],
            "Rank": [1],
            "Channel": ["Dual"],
            "ECC": ["No"],
            "Unbuffered": ["Yes"],
            "SPD Profile": ["JEDEC"],
            "XMP Profile": ["Profile 1"],
        })
        result = detect_hardware_standards(
            dataframe,
            text="DDR5_SPD_XMP",
            structural_only=True,
        )
        detected = set(result["detected_ids"])
        self.assertTrue({"DDR5", "SPD", "XMP"} <= detected)
        profile = profile_hardware_dataframe(dataframe)
        mapping = profile["column_mapping"]
        self.assertEqual(mapping["Data Rate"], "attributes.memory.data_rate")
        self.assertEqual(mapping["Frequency"], "attributes.memory.frequency")
        self.assertEqual(profile["unknown_fields"], [])

    def test_detects_storage_reliability_and_maps_smart_metrics(self):
        dataframe = pd.DataFrame({
            "SMART Attributes": ['[{"id": 9, "name": "Power_On_Hours"}]'],
            "Power On Hours": [1200],
            "Power Cycles": [45],
            "Host Reads": ["1.2 TB"],
            "Host Writes": ["0.8 TB"],
            "Percentage Used": [105],
            "Available Spare": [99],
            "Media Errors": [0],
            "Unsafe Shutdowns": [2],
            "Reallocated Sectors": [0],
            "Pending Sectors": [0],
            "TBW": [12.5],
            "IOPS": [50000],
            "Read Latency (ms)": [0.4],
            "Write Latency (ms)": [0.6],
            "NVMe Command Set": ["NVM"],
            "NVMe Command Opcode": ["0x02"],
            "ATA Version": ["ACS-4"],
            "SCSI Peripheral Device Type": ["direct access"],
            "SFF Form Factor": ["2.5-inch"],
            "SFF Connector": ["SFF-8639"],
            "SFF Enclosure": ["U.2"],
            "SNIA Dictionary Term": ["host interface"],
        })

        result = detect_hardware_standards(dataframe, structural_only=True)
        detected = set(result["detected_ids"])
        self.assertTrue({
            "SMART", "JEDEC_SSD_ENDURANCE", "NVME",
            "NVME_NVM_COMMAND_SET", "ATA_ACS", "SCSI", "SFF", "SNIA",
        } <= detected)

        profile = profile_hardware_dataframe(dataframe)
        self.assertEqual(profile["unknown_fields"], [])
        self.assertEqual(
            profile["column_mapping"]["Power On Hours"],
            "attributes.storage.power_on_hours",
        )
        self.assertEqual(
            profile["column_mapping"]["Read Latency (ms)"],
            "attributes.storage.read_latency",
        )

    def test_generic_identifiers_and_link_fields_do_not_claim_protocol(self):
        result = detect_hardware_standards(
            pd.DataFrame(
                {
                    "Vendor ID": ["0x8086"],
                    "Product ID": ["0x1234"],
                    "Link Speed": ["16 GT/s"],
                    "Capacity": [1000],
                }
            )
        )
        self.assertEqual(result["detected_ids"], [])

    def test_nvme_version_does_not_also_claim_base_specification(self):
        version_only = detect_hardware_standards(
            pd.DataFrame({"NVMe Version": ["2.0"]}),
            structural_only=True,
        )
        self.assertEqual(version_only["detected_ids"], ["NVME"])

        explicit_interface = detect_hardware_standards(
            pd.DataFrame({
                "Storage Interface": ["NVMe"],
                "NVMe Version": ["2.0"],
            }),
            structural_only=True,
        )
        self.assertEqual(explicit_interface["detected_ids"], ["NVME"])
        nvme = next(
            item
            for item in explicit_interface["detected_standards"]
            if item["id"] == "NVME"
        )
        self.assertEqual(nvme["evidence"][0]["matched_values"], ["NVMe"])
        self.assertIn("Storage Interface", nvme["evidence"][0]["matched_fields"])
        self.assertEqual(nvme["compliance_status"], "not_assessed")
        self.assertEqual(nvme["claim_type"], "detected_signal")

        explicit_base = detect_hardware_standards(
            pd.DataFrame({"NVMe Base Version": ["2.0"]}),
            structural_only=True,
        )
        self.assertEqual(explicit_base["detected_ids"], ["NVME_BASE"])

    def test_generic_electrical_aliases_do_not_claim_ipmi(self):
        result = detect_hardware_standards(
            text=["Voltage", "Temperature sensor", "Fan speed"]
        )
        self.assertNotIn("IPMI", result["detected_ids"])

    def test_structural_detection_reports_evidence_for_contextual_bus_fields(self):
        dataframe = pd.DataFrame(
            {
                "PCI_Address": ["0000:01:00.0"],
                "Vendor_ID": ["0x8086"],
                "Device_ID": ["0x1234"],
                "Current_Generation": ["Gen 4"],
                "Max_Lane_Width": [16],
                "Negotiated_Lane_Width": [8],
                "Protocol_Version": ["NVMe 2.0"],
                "Namespace_Count_Reported": [2],
            }
        )

        result = detect_hardware_standards(
            dataframe,
            text="PCIe_NVMe",
            structural_only=True,
        )
        detected = {
            item["id"]: item for item in result["detected_standards"]
        }
        self.assertTrue({"PCI", "PCIE", "NVME"} <= detected.keys())
        self.assertTrue(
            all(item["evidence"] for item in detected.values())
        )

    def test_sensor_matching_uses_specific_measurement_meaning(self):
        dataframe = pd.DataFrame(
            {
                "Current_Generation": ["Gen 4"],
                "Power_Voltage": [12.0],
                "Power_Current": [2.5],
            }
        )

        profile = profile_hardware_dataframe(dataframe)
        sensors = {
            item["source_column"]: item["sensor_id"]
            for item in profile["recognized_sensors"]
        }
        self.assertNotIn("Current_Generation", sensors)
        self.assertEqual(sensors["Power_Voltage"], "voltage")
        self.assertEqual(sensors["Power_Current"], "current")

    def test_ambiguous_monitoring_headers_do_not_claim_redfish_or_ipmi(self):
        dataframe = pd.DataFrame(
            {
                "System Manufacturer": ["Dell"],
                "BIOS Vendor": ["Dell Inc."],
                "Processor": ["Xeon"],
                "Memory Device": ["DDR5"],
                "Fan Speed": ["4200 RPM"],
                "Temperature Sensor": ["CPU"],
                "BMC Status": ["Healthy"],
            }
        )

        result = detect_hardware_standards(dataframe)
        ids = set(result["detected_ids"])

        self.assertIn("SMBIOS", ids)
        self.assertIn("CIM", ids)
        self.assertNotIn("REDFISH", ids)
        self.assertNotIn("IPMI", ids)

    def test_ai_context_contains_hardware_standards_metadata(self):
        standards = detect_hardware_standards(
            text="UEFI firmware version and Secure Boot configuration"
        )
        context = _build_ai_context(
            {
                "hardware_standards": standards,
                "total_production": 100,
                "record_count": 1,
            }
        )

        self.assertEqual(
            context["hardware_standards"]["detected_ids"],
            ["UEFI"],
        )

    def test_text_detection_does_not_require_dataframe(self):
        result = detect_hardware_standards(
            text="ACPI thermal zone power state battery"
        )

        self.assertEqual(result["detected_ids"], ["ACPI", "ACPI_THERMAL"])
        self.assertIn("thermal", result["physical_hardware_focus"])

    def test_hardware_profile_maps_known_and_reports_unknown_columns(self):
        dataframe = pd.DataFrame(
            {
                "System Manufacturer": ["Acme"],
                "CPU Temperature": [72],
                "Vendor Diagnostic Flag": ["ok"],
            }
        )

        profile = profile_hardware_dataframe(dataframe)

        self.assertEqual(
            profile["column_mapping"]["System Manufacturer"],
            "attributes.system_manufacturer",
        )
        self.assertEqual(
            profile["unknown_fields"],
            [{
                "source_column": "Vendor Diagnostic Flag",
                "inferred_category": None,
                "inferred_type": "string",
                "inferred_meaning": (
                    "Meaning cannot be inferred reliably from available data."
                ),
            }],
        )
        self.assertEqual(profile["raw_columns"], list(dataframe.columns))
        self.assertTrue(profile["raw_values_preserved"])

    def test_normalization_keeps_raw_values_for_known_and_unknown_columns(self):
        dataframe = pd.DataFrame(
            {
                "System Manufacturer": ["Acme"],
                "CPU Temperature": [72],
                "Uncatalogued Diagnostic": ["vendor-value"],
            }
        )

        normalized = normalize_manufacturing_dataframe(
            dataframe,
            require_production=False,
        )
        attributes = normalized.records[0].attributes

        self.assertEqual(attributes["system_manufacturer"], "Acme")
        self.assertEqual(attributes["cpu_temperature"], 72)
        self.assertEqual(
            attributes["Uncatalogued_Diagnostic"],
            "vendor-value",
        )
        self.assertEqual(dataframe["CPU Temperature"].iloc[0], 72)

    def test_unknown_hardware_field_is_classified_without_discarding_it(self):
        dataframe = pd.DataFrame(
            {
                "Chassis Fan Speed": [1800],
                "Uncatalogued Vendor Metric": ["raw"],
            }
        )

        classification = classify_analysis_dataset(dataframe)
        profile = classification["hardware_profile"]

        self.assertTrue(classification["analyses"]["general"]["ready"])
        self.assertIn("hardware", classification["domains"])
        unknown_by_column = {
            field["source_column"]: field["inferred_category"]
            for field in profile["unknown_fields"]
        }
        self.assertEqual(
            unknown_by_column["Uncatalogued Vendor Metric"],
            None,
        )
        self.assertIn(
            {
                "source_column": "Chassis Fan Speed",
                "sensor_id": "fan_speed",
                "unit": "rpm",
                "category": "power_thermal",
                "domains": ["power_thermal"],
            },
            profile["recognized_sensors"],
        )

    def test_connectivity_fields_are_not_classified_as_manufacturing_analyses(self):
        classification = classify_analysis_dataset(
            pd.DataFrame(
                {
                    "PCI_Address": ["0000:01:00.0"],
                    "Current_Generation": ["Gen 4"],
                    "Machine_Status": ["online"],
                }
            )
        )

        self.assertEqual(classification["analysis_type"], "hardware_connectivity")
        self.assertEqual(classification["domain"], "hardware")
        self.assertEqual(classification["domains"], ["hardware"])
        self.assertFalse(classification["analyses"]["machine"]["ready"])
        self.assertIn(
            "not_applicable_reason",
            classification["analyses"]["machine"],
        )

    def test_unit_alias_normalization(self):
        self.assertEqual(normalize_unit_label("°C"), "Cel")
        self.assertEqual(normalize_unit_label("GiB"), "GiBy")
        self.assertEqual(normalize_unit_label("made-up-unit"), "made-up-unit")


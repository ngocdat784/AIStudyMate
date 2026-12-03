import io
import unittest

from openpyxl import Workbook, load_workbook
import pandas as pd

from app.services.hardware_connectivity_analysis import analyze_connectivity_time_series
from app.services.hardware_domain_validation import (
    validate_bus_connectivity_data,
    validate_memory_data,
    validate_power_thermal_data,
)
from app.services.hardware_workbook_analysis import analyze_hardware_workbook


def _phase_one_workbook() -> bytes:
    workbook = Workbook()
    readme = workbook.active
    readme.title = "README"
    readme.append(["HardwareAI test workbook"])
    readme.append(["Purpose", "Synthetic coverage for hardware standards"])

    sheets = {
        "SMBIOS_DMI": [
            ["Workbook title"],
            [],
            [
                "record_id", "smbios_structure_type", "structure_name", "handle",
                "manufacturer", "product_name", "physical_or_firmware",
            ],
            *[
                [f"S{kind}", kind, name, f"0x{kind:04X}", "Example", name, category]
                for kind, name, category in (
                    (0, "BIOS Information", "firmware_metadata"),
                    (1, "System Information", "physical_inventory"),
                    (2, "Baseboard Information", "physical_inventory"),
                    (3, "System Enclosure", "physical_inventory"),
                    (4, "Processor Information", "physical_inventory"),
                    (17, "Memory Device", "physical_inventory"),
                )
            ],
        ],
        "UEFI_Firmware": [
            ["variable_name", "vendor_guid", "value_raw", "attributes", "boot_related"],
            ["BootOrder", "guid", "0001", "NV|BS|RT", "yes"],
            ["SecureBoot", "guid", "1", "NV|BS|RT", "yes"],
            ["SetupMode", "guid", "0", "NV|BS|RT", "yes"],
        ],
        "ACPI_Devices": [
            ["acpi_object_path", "object_type", "hardware_id", "resource_type", "resource_value", "power_state", "notes"],
            [r"\_SB.PCI0.THM0", "ThermalZone", "N/A", "temperature", 42, "active", "Celsius"],
        ],
        "CIM_Inventory": [
            ["cim_namespace", "cim_class", "property_name", "property_value", "data_type", "unit"],
            ["root\\cimv2", "Win32_Processor", "NumberOfCores", 8, "uint32", "count"],
        ],
        "Redfish_Thermal": [
            ["resource_uri", "resource_type", "member_id", "sensor_name", "reading_type", "reading", "reading_units", "status_health", "status_state", "timestamp"],
            ["/redfish/v1/Chassis/1/Thermal", "Thermal", "CPU_Temp", "CPU Package", "Temperature", 61, "Celsius", "OK", "Enabled", "2026-11-28T08:00:00+07:00"],
            ["/redfish/v1/Chassis/1/Thermal", "Thermal", "CPU_Temp", "CPU Package", "Temperature", 62, "Celsius", "OK", "Enabled", "2026-11-28T08:01:00+07:00"],
        ],
        "IPMI_Sensors": [
            ["sensor_number", "sensor_name", "sensor_type", "reading_value", "unit", "lower_critical", "upper_critical", "event_status", "sensor_owner", "timestamp"],
            ["0x01", "CPU Temp", "Temperature", 58, "degrees C", 5, 95, "OK", "BMC", "2026-11-28T08:00:00+07:00"],
        ],
        "PI_Phases": [
            ["phase", "component", "responsibility", "classification"],
            *[[phase, phase, "Example phase", "firmware_architecture"] for phase in ("SEC", "PEI", "DXE", "BDS", "RT")],
        ],
        "Mixed_Unknown_Columns": [
            ["Device Label", "Vendor ID", "Product ID", "FW Build", "Temp_C", "MysteryMetric77", "Collected At", "Raw Payload"],
            ["Example USB Controller", "0x1234", "0x5678", "1.2.3-test", 39, 0.0042, "2026-11-28T08:00:00+07:00", '{"mode":"test"}'],
            ["Example PCI Device", "0x8086", "0x1234", "N/A", 44, 0.0051, "2026-11-28T08:01:00+07:00", '{"link_width":8}'],
        ],
        "Expected_Detection": [
            ["test_id", "test_objective", "expected_result", "severity"],
            *[
                [f"T{index:02}", f"Phase 1 objective {index}", "Verify behavior", "high"]
                for index in range(1, 14)
            ],
        ],
    }
    for name, rows in sheets.items():
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _connectivity_workbook(
    *,
    invalid_values: bool = False,
    mismatched_m2_version: bool = False,
) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    sheet_rows = {
        "PCIe_Link": [
            [
                "PCI_Address", "Vendor_ID", "Device_ID", "Device_Name",
                "Current_Generation", "Max_Lane_Width",
                "Negotiated_Lane_Width", "Link_Speed", "Link Speed Unit",
            ],
            [
                "not-a-bdf" if invalid_values else "0000:01:00.0",
                "0xGGGG" if invalid_values else "0x8086",
                "0x1234", "NIC-1", "Gen 4", 8,
                16 if invalid_values else 8, "16 GT/s", "gt/s",
            ],
        ],
        "PCIe_CEM": [
            ["Card_Length_mm", "Connector_Type"],
            [312, "x16"],
        ],
        "M.2": [
            [
                "Device_Name", "Key", "Form_Factor", "Protocol",
                "M.2 protocol version",
            ],
            [
                "SSD-1", "M", "2280", "NVMe",
                "SATA 3.0" if mismatched_m2_version else "NVMe 2.0",
            ],
        ],
        "USB_Devices": [
            ["Protocol_Version", "Vendor_ID", "Device_ID", "Port", "Speed"],
            ["USB 3.2", "0x1234", "0x5678", "1", "5 Gbps"],
        ],
        "Thunderbolt": [
            ["Generation", "Controller", "Port", "Link_Speed"],
            ["4", "controller-1", "1", "40 Gbps"],
        ],
        "SATA": [
            ["Revision", "Port", "Link_Speed", "Device_Model"],
            ["3.0", "0", "6 Gb/s", "SATA drive"],
        ],
        "SAS": [
            ["Address", "Port", "PHY", "Link_Rate"],
            ["5000c50012345678", "0", "1", "12 Gb/s"],
        ],
        "NVMe": [
            [
                "Device_Name", "Controller_ID", "Namespace_ID",
                "Namespace_Count_Reported", "Protocol_Version",
                "Serial_Number", "Collected_At", "Unknown_Field_Name",
            ],
            [
                "SSD-1", "1", "1",
                "two" if invalid_values else 2, "2.0",
                "nvme-serial-1", "2026-11-29T08:00:00+07:00", "raw",
            ],
            [
                "SSD-1", "1", "1",
                "two" if invalid_values else 2, "2.0",
                "nvme-serial-1", "2026-11-29T08:01:00+07:00", "raw",
            ],
        ],
        "NVMe_MI_Management": [
            ["Property_Name", "Property_Value", "Protocol_Version"],
            ["health", "ok", "1.2"],
        ],
        "SD_Card": [
            ["Card_Type", "Bus_Width", "Speed_Class", "CID", "CSD"],
            ["SDXC", 4, "U3", "cid", "csd"],
        ],
        "SDIO": [
            ["Function_Count", "Function_Number", "Bus_Width", "Interface"],
            [2, 1, 4, "SDIO"],
        ],
        "Expected_Detection": [
            ["Test_ID", "Test_Objective", "Expected_Result", "Severity"],
            *[
                [f"T{index:02}", f"Connectivity test {index}", "Verify", "high"]
                for index in range(1, 19)
            ],
        ],
    }
    for name, rows in sheet_rows.items():
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _cpu_workbook() -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    cpu = workbook.create_sheet("CPU_Inventory")
    cpu.append([
        "Processor_ID", "Architecture", "Microarchitecture", "Cores", "Threads",
        "Cache_L1", "Cache_L2", "Cache_L3", "Instruction_Set",
        "Base_Frequency", "Boost_Frequency", "TDP", "Package_Power",
        "Thermal_Limit", "NUMA_Nodes", "Virtualization",
    ])
    cpu.append([
        "CPU-01", "AMD64", "Zen 4", 16, 32, "1 MB", "16 MB", "64 MB",
        "AMD64/AVX2", "3.7 GHz", "5.7 GHz", "170 W", "185 W",
        "95 C", 2, "AMD-V",
    ])
    cpuid = workbook.create_sheet("CPUID")
    cpuid.append([
        "Processor_ID", "CPUID_Vendor", "CPUID_Family", "CPUID_Model",
        "CPUID_Stepping", "CPUID_Features",
    ])
    cpuid.append([
        "CPU-01", "AuthenticAMD", 25, 97, 2, "AVX2,SSE4.2",
    ])
    acpi = workbook.create_sheet("ACPI_Processor")
    acpi.append(["Processor_ID", "P_State", "C_State", "Thermal_Limit", "Package_Power"])
    acpi.append(["CPU-01", "P0", "C6", "95 C", "185 W"])
    spec = workbook.create_sheet("SPEC_CPU")
    spec.append(["Processor_ID", "SPEC_CPU_Benchmark", "SPEC_CPU_Score", "SPEC_CPU_Run_Count"])
    spec.append(["CPU-01", "SPEC CPU 2017", 125.4, 3])
    expected = workbook.create_sheet("Expected_Detection")
    expected.append(["Test_ID", "Test_Description", "Expected_Result", "Priority"])
    for index in range(1, 19):
        expected.append([
            f"T{index:02}",
            f"CPU Phase 3 criterion {index}",
            "Verify CPU processor analysis",
            "P0",
        ])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _gpu_workbook() -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    gpu = workbook.create_sheet("GPU_Inventory")
    gpu.append([
        "GPU_ID", "GPU_Architecture", "Compute_Units", "Shader_Cores",
        "CUDA_Cores", "Tensor_Cores", "RT_Cores", "VRAM_Capacity",
        "Memory_Bandwidth", "Memory_Bus_Width", "GPU_Clock",
        "Power_Limit", "GPU_Utilization", "GPU_Temperature",
        "Ray_Tracing_Support",
    ])
    gpu.append([
        "GPU-01", "Ada Lovelace", 142, 18176, 18176, 568, 142,
        "24 GB", "960 GB/s", "384-bit", "2520 MHz", "450 W", 72,
        "67 C", "yes",
    ])
    vulkan = workbook.create_sheet("Vulkan_API")
    vulkan.append(["GPU_ID", "Vulkan_Version", "Feature_Set"])
    vulkan.append(["GPU-01", "1.3", "Ray tracing"])
    cuda = workbook.create_sheet("CUDA")
    cuda.append(["GPU_ID", "CUDA_Version", "Compute_Capability", "CUDA_Cores"])
    cuda.append(["GPU-01", "12.4", "8.9", 18176])
    display = workbook.create_sheet("DisplayPort")
    display.append(["GPU_ID", "DisplayPort_Version", "Lane_Count"])
    display.append(["GPU-01", "2.1", 4])
    expected = workbook.create_sheet("Expected_Detection")
    expected.append(["Test_ID", "Test_Description", "Expected_Result", "Priority"])
    for index in range(1, 19):
        expected.append([
            f"T{index:02}",
            f"GPU Phase 4 criterion {index}",
            "Verify GPU graphics analysis",
            "P0",
        ])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _memory_workbook() -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    memory = workbook.create_sheet("DDR5_SPD")
    memory.append([
        "Memory Type", "Capacity", "Module Count", "Data Rate",
        "Frequency", "CAS Latency", "Timings", "Voltage", "Rank",
        "Channel", "ECC", "Registered", "Unbuffered", "SPD Profile",
        "XMP Profile", "EXPO Profile",
    ])
    memory.append([
        "DDR5", "32 GB", 2, "6400 MT/s", "3200 MHz", 32,
        "32-39-39-102", "1.1 V", 1, "Dual", "No", "No", "Yes",
        "JEDEC", "Profile 1", "Profile A",
    ])
    lpddr = workbook.create_sheet("LPDDR5")
    lpddr.append(["Memory Type", "Data Rate", "Frequency", "Voltage"])
    lpddr.append(["LPDDR5X", "8448 MT/s", "4224 MHz", "0.5 V"])
    expected = workbook.create_sheet("Expected_Detection")
    expected.append(["Test_ID", "Test_Description", "Expected_Result", "Priority"])
    for index in range(1, 19):
        expected.append([
            f"T{index:02}",
            f"Memory Phase 5 criterion {index}",
            "Verify memory architecture analysis",
            "P0",
        ])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _storage_reliability_workbook() -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Storage_Reliability"
    worksheet.append([
        "SMART Attributes", "Power On Hours", "Power Cycles",
        "Host Reads", "Host Writes", "Percentage Used", "Available Spare",
        "Media Errors", "Unsafe Shutdowns", "Reallocated Sectors",
        "Pending Sectors", "TBW", "IOPS", "Read Latency (ms)",
        "Write Latency (ms)", "NVMe Command Set", "NVMe Command Opcode",
    ])
    worksheet.append([
        '[{"id": 9, "name": "Power_On_Hours"}]', 1200, 45, "1.2 TB",
        "0.8 TB", 105, 101, 0, 2, 0, -1, 12.5, 50000, 0.4, 0.6,
        "NVM", "0x02",
    ])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _lane_width_workbook() -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "PCIe_Topology"
    worksheet.append([
        "Device_Name",
        "Max_Lane_Width",
        "Negotiated_Lane_Width",
    ])
    for device_name, maximum, negotiated in (
        ("GPU-01", "x16", "x16"),
        ("NVME-CTRL-01", "x4", "x4"),
        ("NIC-01", "x8", "x4"),
        ("WIFI-01", "x1", "x1"),
        ("OTHER-01", "x4", "x2"),
    ):
        worksheet.append([device_name, maximum, negotiated])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


class HardwareWorkbookAnalysisTests(unittest.TestCase):
    def test_power_thermal_validator_counts_bad_values_and_rows_separately(self):
        dataframe = pd.DataFrame({
            "Humidity": [45, 101, 55],
            "Fan Speed": [1200, -1, 0],
            "Power Factor": [0.95, 1.2, 0.8],
        })
        result = validate_power_thermal_data([
            (
                "Power_Thermal",
                dataframe,
                {
                    "Humidity": "attributes.power_thermal.humidity",
                    "Fan Speed": "attributes.power_thermal.fan_speed",
                    "Power Factor": "attributes.power_thermal.power_factor",
                },
            )
        ])

        self.assertEqual(result["invalid_values_count"], 3)
        self.assertEqual(result["invalid_rows_count"], 1)
        self.assertEqual(result["invalid_rows_by_sheet"]["Power_Thermal"], [2])
        self.assertEqual(result["invalid_fields_by_sheet"]["Power_Thermal"], {
            "Humidity": 1,
            "Fan Speed": 1,
            "Power Factor": 1,
        })

    def test_power_thermal_validator_checks_row_units_without_conversion(self):
        result = validate_power_thermal_data([
            (
                "Thermal",
                pd.DataFrame({
                    "Temperature": ["-10 C", 41, "42 C"],
                    "Unit": ["Celsius", "mV", "F"],
                }),
                {"Temperature": "attributes.power_thermal.temperature"},
            )
        ])

        self.assertEqual(result["invalid_values_count"], 2)
        self.assertEqual(result["invalid_rows_by_sheet"]["Thermal"], [2, 3])

    def test_power_thermal_workbook_preserves_values_and_classifies_sensors(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "PMBus_Telemetry"
        worksheet.append([
            "PMBus Command", "Output Voltage", "Output Current",
            "Output Power", "Fan Speed", "Collected At",
        ])
        worksheet.append([
            "READ_VOUT", "12 V", "4 A", "48 W", "1200 RPM",
            "2026-03-01T10:00:00+07:00",
        ])
        worksheet.append([
            "READ_VOUT", "12.1 V", "4.1 A", "49.6 W", "1250 RPM",
            "2026-03-01T10:01:00+07:00",
        ])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "Power_Thermal_Test.xlsx",
            output.getvalue(),
        )

        self.assertIsNotNone(result)
        assert result is not None
        analysis = result["hardware_workbook_analysis"]
        self.assertEqual(result["analysis_type"], "hardware_power_thermal")
        self.assertIn("PMBUS", result["hardware_standards"]["detected_ids"])
        self.assertEqual(
            analysis["sheet_profiles"][0]["column_mapping"]["Output Voltage"],
            "attributes.power_thermal.output_voltage",
        )
        self.assertEqual(
            analysis["power_thermal_validation"]["quality_score"],
            100,
        )
        voltage_reading = next(
            item
            for item in analysis["sensor_readings"]
            if item["source_column"] == "Output Voltage"
        )
        self.assertEqual(voltage_reading["reading"], 12)
        self.assertEqual(voltage_reading["raw_value"], "12 V")
        self.assertEqual(voltage_reading["raw_unit"], "V")
        self.assertEqual(voltage_reading["unit"], "V")
        self.assertEqual(voltage_reading["source_standard"], "PMBus")
        self.assertTrue(
            next(
                item
                for item in result["hardware_standards"]["detected_standards"]
                if item["id"] == "PMBUS"
            )["deeply_analyzed"]
        )
        self.assertGreater(
            analysis["connectivity_time_series"]["series_count"],
            0,
        )
        self.assertTrue(analysis["raw_values_preserved"])
        specialized = result["specialized_hardware_analysis"]
        self.assertEqual(specialized["scope"], "per_sheet")
        self.assertEqual(specialized["sheet_count"], 1)
        power_analysis = specialized["sheets"][0]["analysis"]
        power = next(
            item
            for item in power_analysis["analyzers"]
            if item["analyzer_id"] == "power"
        )
        self.assertEqual(power["status"], "completed")
        self.assertTrue(power["evidence"])

    def test_reads_sheets_independently_and_detects_phase_one_signatures(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase1_System_Firmware_Test.xlsx",
            _phase_one_workbook(),
        )

        self.assertIsNotNone(result)
        assert result is not None
        ingestion = result["ingestion"]
        self.assertEqual(ingestion["total_sheets"], 10)
        self.assertEqual(ingestion["sheets_with_data"], 9)
        self.assertEqual(ingestion["sheets"][1]["header_row"], 3)
        self.assertEqual(ingestion["sheets"][1]["record_count"], 6)
        self.assertTrue(ingestion["source_preserved"])
        self.assertEqual(len(ingestion["source_file_sha256"]), 64)
        self.assertEqual(len(result["hardware_workbook_analysis"]["sheet_profiles"]), 8)
        self.assertEqual(result["analysis_type"], "system_hardware_firmware")
        self.assertEqual(
            ingestion["sheets"][2]["detected_standards"],
            ["UEFI"],
        )

        self.assertEqual(
            result["standards_detection"]["SMBIOS"]["structures"],
            [0, 1, 2, 3, 4, 17],
        )
        self.assertEqual(
            result["standards_detection"]["PI"]["phases"],
            ["SEC", "PEI", "DXE", "BDS", "RT"],
        )
        self.assertTrue(all(
            result["standards_detection"][standard]["detected"]
            for standard in (
                "SMBIOS", "DMI", "UEFI", "ACPI", "CIM", "Redfish", "IPMI", "PI"
            )
        ))
        self.assertEqual(
            result["hardware_workbook_analysis"]["sheet_profiles"][0][
                "column_mapping"
            ]["product_name"],
            "attributes.hardware.product_name",
        )
        profiles = {
            profile["source_sheet"]: profile["column_mapping"]
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            profiles["UEFI_Firmware"]["variable_name"],
            "attributes.firmware.variable_name",
        )
        self.assertEqual(
            profiles["ACPI_Devices"]["power_state"],
            "attributes.acpi.power_state",
        )
        self.assertEqual(
            profiles["CIM_Inventory"]["property_name"],
            "attributes.cim.property_name",
        )
        self.assertEqual(
            profiles["Redfish_Thermal"]["reading"],
            "attributes.sensor_value",
        )
        self.assertEqual(
            profiles["Redfish_Thermal"]["resource_type"],
            "attributes.redfish.resource_type",
        )
        self.assertNotEqual(
            profiles["Redfish_Thermal"]["resource_type"],
            "attributes.acpi.resource_type",
        )
        self.assertEqual(
            profiles["IPMI_Sensors"]["sensor_number"],
            "attributes.ipmi.sensor_number",
        )
        phase_profile = next(
            profile
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
            if profile["source_sheet"] == "PI_Phases"
        )
        self.assertEqual(
            phase_profile["column_mapping"]["phase"],
            "attributes.firmware.phase",
        )
        acpi_evidence = next(
            standard
            for standard in result["hardware_standards"]["detected_standards"]
            if standard["id"] == "ACPI"
        )["evidence"]
        self.assertIn(
            r"\_SB.PCI0.THM0",
            acpi_evidence[0]["matched_values"],
        )

        self.assertEqual(
            set(result["hardware_standards"]["detected_ids"]),
            {
                "SMBIOS", "DMI", "UEFI", "ACPI", "ACPI_THERMAL", "CIM",
                "REDFISH", "REDFISH_THERMAL", "IPMI", "IPMI_SENSOR_DATA",
                "UEFI_PI",
            },
        )
        phase_report = result["hardware_workbook_analysis"]["phase1_test_report"]
        self.assertEqual(phase_report["total_count"], 13)
        self.assertEqual(phase_report["failed_count"], 0)
        self.assertEqual(phase_report["status"], "PASS")
        pi_evidence = next(
            item["evidence"]
            for item in phase_report["results"]
            if item["test_id"] == "T09"
        )
        self.assertIn("Canonical UEFI phases found:", pi_evidence)
        self.assertIn("additional worksheet phases:", pi_evidence)
        self.assertEqual(
            result["data_processing"]["rows_after_deduplication"],
            result["data_quality"]["data_rows"],
        )
        self.assertEqual(
            result["dataset_classification"]["analysis_type"],
            "system_hardware_firmware",
        )
        self.assertFalse(result["dataset_classification"]["analyses"]["quality"]["ready"])
        self.assertFalse(result["dataset_classification"]["analyses"]["machine"]["ready"])
        smbios_evidence = next(
            standard
            for standard in result["hardware_standards"]["detected_standards"]
            if standard["id"] == "SMBIOS"
        )["evidence"]
        self.assertEqual(
            set(smbios_evidence[0]["matched_values"]),
            {"0", "1", "2", "3", "4", "17"},
        )

    def test_specialized_analyzer_preserves_excel_rows_with_preamble(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "PMBus_Telemetry"
        worksheet.append(["Hardware telemetry export"])
        worksheet.append([])
        worksheet.append([
            "Sensor", "Value", "Unit", "Device", "Output Voltage",
        ])
        worksheet.append([
            "CPU Package Temperature",
            87,
            "deg C",
            "Intel Core i7",
            "12 V",
        ])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "PMBus_Telemetry.xlsx",
            output.getvalue(),
        )

        assert result is not None
        sheet_analysis = result["specialized_hardware_analysis"]["sheets"][0]
        cpu = next(
            item
            for item in sheet_analysis["analysis"]["analyzers"]
            if item["analyzer_id"] == "cpu"
        )
        evidence = next(
            item
            for item in cpu["evidence"]
            if item["attribute"] == "cpu.package_temperature"
        )
        self.assertEqual(evidence["source_row"], 4)
        self.assertEqual(evidence["source_column"], "Value")
        self.assertEqual(evidence["source_label_column"], "Sensor")

    def test_connectivity_workbook_has_domain_classification_and_evidence(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase2_Connectivity_Test.xlsx",
            _connectivity_workbook(),
        )

        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_connectivity")
        self.assertEqual(
            result["dataset_classification"]["domain"],
            "hardware",
        )
        self.assertEqual(
            set(result["dataset_classification"]["domains"]),
            {"bus_connectivity", "storage", "hardware_interface"},
        )
        self.assertEqual(result["kpis"], [])
        self.assertEqual(
            set(result["hardware_standards"]["detected_ids"]),
            {
                "PCI", "PCIE", "PCIE_CEM", "PCIE_M2", "USB",
                "THUNDERBOLT", "SATA", "SAS", "NVME", "NVME_BASE", "NVME_MI",
                "SD", "SDIO",
            },
        )
        self.assertTrue(all(
            standard["evidence"]
            for standard in result["hardware_standards"]["detected_standards"]
        ))
        self.assertTrue(all(
            item["evidence"]
            for item in result["standards_detection"].values()
            if item["detected"]
        ))
        self.assertTrue(all(
            item["evidence_validated"]
            for item in result["hardware_standards"]["detected_standards"]
        ))
        mapping_by_sheet = {
            item["source_sheet"]: item["column_mapping"]
            for item in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            mapping_by_sheet["NVMe_MI_Management"]["Property_Name"],
            "attributes.nvme.mi.property_name",
        )
        self.assertEqual(
            mapping_by_sheet["NVMe_MI_Management"]["Property_Value"],
            "attributes.nvme.mi.property_value",
        )
        self.assertNotEqual(
            mapping_by_sheet["NVMe_MI_Management"]["Property_Name"],
            "attributes.cim.property_name",
        )
        self.assertEqual(
            mapping_by_sheet["PCIe_Link"]["Current_Generation"],
            "attributes.pcie.generation",
        )
        self.assertEqual(
            mapping_by_sheet["PCIe_Link"]["Vendor_ID"],
            "attributes.pci_vendor_id",
        )
        self.assertEqual(
            mapping_by_sheet["M.2"]["M.2 protocol version"],
            "attributes.pcie.m2.protocol_version",
        )
        self.assertGreater(
            result["cross_sheet_relationships"]["relationship_count"],
            0,
        )
        self.assertGreater(
            result["cross_sheet_relationships"]["linked_row_pair_count"],
            0,
        )
        self.assertTrue(any(
            item["relationship_type"] == "declared_protocol_compatibility"
            for item in result["cross_sheet_relationships"]["relationships"]
        ))
        self.assertEqual(
            result["connectivity_time_series"]["status"],
            "available",
        )
        self.assertGreaterEqual(
            result["connectivity_time_series"]["point_count"],
            2,
        )
        report = result["hardware_workbook_analysis"]["test_report"]
        self.assertEqual(report["total_count"], 18)
        self.assertTrue(all(
            item["objective"] != "Expected_Detection criterion is missing"
            for item in report["results"]
        ))
        self.assertEqual(
            {item["test_id"] for item in report["results"]},
            {f"T{index:02}" for index in range(1, 19)},
        )
        self.assertEqual(report["status"], "PASS")
        series_metrics = {
            item["metric"]: item
            for item in result["connectivity_time_series"]["series"]
        }
        self.assertIn("nvme.namespace_count_reported", series_metrics)
        self.assertEqual(
            series_metrics["nvme.namespace_count_reported"]["point_count"],
            2,
        )

    def test_connectivity_domain_validation_rejects_bad_identifiers_and_counts(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase2_Connectivity_Test.xlsx",
            _connectivity_workbook(invalid_values=True),
        )

        assert result is not None
        validation = result["hardware_domain_validation"]
        self.assertEqual(validation["status"], "warning")
        self.assertLess(validation["quality_score"], 100)
        self.assertIn("PCIe_Link.PCI_Address", validation["invalid_values"])
        self.assertIn("PCIe_Link.Vendor_ID", validation["invalid_values"])
        self.assertIn("NVMe.Namespace_Count_Reported", validation["invalid_values"])
        self.assertEqual(
            result["data_quality"]["quality_score"],
            validation["quality_score"],
        )

    def test_lane_width_accepts_x_prefix_and_reports_normalized_value(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase2_Lane_Widths.xlsx",
            _lane_width_workbook(),
        )

        assert result is not None
        validation = result["hardware_domain_validation"]
        lane_check = next(
            check
            for check in validation["checks"]
            if check["field"] == "pcie.negotiated_lane_width"
        )
        self.assertEqual(lane_check["status"], "passed")
        consistency = next(
            check
            for check in validation["checks"]
            if check["field"] == "pcie.max_vs_negotiated_lane_width"
        )
        self.assertEqual(consistency["status"], "passed")
        self.assertEqual(consistency["checked_values"], 5)
        records = result["hardware_workbook_analysis"]["connectivity_analysis"]["records"]
        self.assertEqual(
            {record["normalized_max_lane_width"] for record in records},
            {16, 8, 4, 1},
        )

    def test_memory_workbook_is_classified_and_separates_mhz_mts(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase5_Memory_Test.xlsx",
            _memory_workbook(),
        )
        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_ram_memory")
        detected = set(result["hardware_standards"]["detected_ids"])
        self.assertTrue({"DDR5", "LPDDR", "SPD", "XMP", "EXPO"} <= detected)
        profiles = {
            profile["source_sheet"]: profile["column_mapping"]
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            profiles["DDR5_SPD"]["Data Rate"],
            "attributes.memory.data_rate",
        )
        self.assertEqual(
            profiles["DDR5_SPD"]["Frequency"],
            "attributes.memory.frequency",
        )
        validation = result["memory_validation"]
        self.assertGreater(validation["assessed_values"], 0)
        self.assertEqual(validation["invalid_rows_count"], 0)
        report = result["hardware_workbook_analysis"]["test_report"]
        self.assertEqual(report["total_count"], 18)

    def test_storage_workbook_maps_smart_fields_and_counts_invalid_rows_once(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase6_Storage_Reliability_Test.xlsx",
            _storage_reliability_workbook(),
        )

        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_storage_reliability")
        detected = set(result["hardware_standards"]["detected_ids"])
        self.assertTrue({
            "SMART", "JEDEC_SSD_ENDURANCE", "NVME_BASE",
            "NVME_NVM_COMMAND_SET",
        } <= detected)
        validation = result["storage_validation"]
        self.assertEqual(validation["status"], "warning")
        self.assertEqual(validation["invalid_values_count"], 2)
        self.assertEqual(validation["invalid_rows_count"], 1)
        self.assertEqual(
            validation["invalid_rows_by_sheet"]["Storage_Reliability"],
            [2],
        )
        self.assertEqual(
            validation["invalid_fields_by_sheet"]["Storage_Reliability"],
            {"Available Spare": 1, "Pending Sectors": 1},
        )
        self.assertEqual(result["data_quality"]["quality_score_scope"], "storage_reliability_validation")
        self.assertEqual(
            result["hardware_workbook_analysis"]["storage_validation"],
            validation,
        )

    def test_gpu_graphics_workbook_is_classified_and_validated(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase4_GPU_Graphics_Test.xlsx",
            _gpu_workbook(),
        )
        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_gpu_graphics")
        detected = set(result["hardware_standards"]["detected_ids"])
        self.assertTrue({"GPU", "VULKAN", "CUDA", "DISPLAYPORT"} <= detected)
        self.assertNotIn("ROCM", detected)
        profiles = {
            profile["source_sheet"]: profile["column_mapping"]
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            profiles["GPU_Inventory"]["VRAM_Capacity"],
            "attributes.gpu.vram_capacity",
        )
        validation = result["gpu_graphics_validation"]
        self.assertGreater(validation["assessed_values"], 0)
        self.assertEqual(validation["invalid_rows_count"], 0)
        report = result["hardware_workbook_analysis"]["test_report"]
        self.assertEqual(report["total_count"], 18)

    def test_cpu_processor_workbook_is_classified_and_validated(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase3_CPU_Processor_Test.xlsx",
            _cpu_workbook(),
        )

        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_cpu_processor")
        detected = set(result["hardware_standards"]["detected_ids"])
        self.assertTrue({
            "AMD64", "CPUID", "ACPI_CPU", "SPEC_CPU",
        } <= detected)
        profiles = {
            profile["source_sheet"]: profile["column_mapping"]
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            profiles["CPU_Inventory"]["Cores"],
            "attributes.cpu_core_count",
        )
        self.assertEqual(
            profiles["CPU_Inventory"]["Threads"],
            "attributes.cpu.threads",
        )
        validation = result["cpu_processor_validation"]
        self.assertIn("cpu_core_count", validation["checked_fields"])
        self.assertGreater(validation["assessed_values"], 0)
        self.assertEqual(validation["invalid_rows_count"], 0)
        report = result["hardware_workbook_analysis"]["test_report"]
        self.assertEqual(report["total_count"], 18)
        self.assertTrue(all(
            item["objective"] != "Expected_Detection criterion is missing"
            for item in report["results"]
        ))

    def test_lane_comparison_without_values_is_not_evaluated(self):
        validation = validate_bus_connectivity_data([
            (
                "PCIe_Link",
                pd.DataFrame({
                    "Max_Lane_Width": [None, None],
                    "Negotiated_Lane_Width": [None, None],
                }),
                {
                    "Max_Lane_Width": "attributes.pcie.max_lane_width",
                    "Negotiated_Lane_Width": (
                        "attributes.pcie.negotiated_lane_width"
                    ),
                },
            )
        ])
        consistency = next(
            check
            for check in validation["checks"]
            if check["field"] == "pcie.max_vs_negotiated_lane_width"
        )
        self.assertEqual(consistency["status"], "not_evaluated")
        self.assertEqual(consistency["checked_values"], 0)

    def test_domain_validation_rejects_mismatched_m2_protocol_version(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase2_Connectivity_Test.xlsx",
            _connectivity_workbook(mismatched_m2_version=True),
        )

        assert result is not None
        validation = result["hardware_domain_validation"]
        self.assertEqual(validation["status"], "warning")
        self.assertEqual(
            validation["invalid_values"]["M.2.m2_protocol_version_mismatch"],
            1,
        )
        report = result["hardware_workbook_analysis"]["test_report"]
        m2_test = next(item for item in report["results"] if item["test_id"] == "T06")
        self.assertEqual(m2_test["status"], "FAIL")

    def test_cross_sheet_relationship_links_slot_controller_and_namespace(self):
        workbook = Workbook()
        workbook.remove(workbook.active)
        topology = workbook.create_sheet("PCIe_Topology")
        topology.append(["PCI_Address", "Root_Port", "Slot_ID", "Device_Name"])
        topology.append(["0000:01:00.0", "RP-1", "SLOT-1", "NVME-CTRL-01"])
        m2 = workbook.create_sheet("M2_Slot")
        m2.append(["Slot_ID", "M.2 socket", "M.2 protocol", "Device_Name"])
        m2.append(["SLOT-1", "M-Key", "NVMe", "NVME-CTRL-01"])
        nvme = workbook.create_sheet("NVMe_Inventory")
        nvme.append(["Device_Name", "Controller_ID", "Namespace_ID", "Serial_Number"])
        nvme.append(["NVME-CTRL-01", "1", "1", "nvme-serial-1"])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "HardwareAI_Relationship_Test.xlsx",
            output.getvalue(),
        )

        assert result is not None
        relationships = result["cross_sheet_relationships"]
        self.assertGreater(relationships["relationship_count"], 0)
        self.assertGreater(relationships["linked_row_pair_count"], 0)
        self.assertTrue(any(
            relationship["key_attribute"] in {
                "pcie.slot_id",
                "pcie.root_port",
                "hardware.device_label",
                "nvme.namespace_id",
            }
            for relationship in relationships["relationships"]
        ))

    def test_keeps_unknown_fields_and_separates_product_id_from_product_name(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase1_System_Firmware_Test.xlsx",
            _phase_one_workbook(),
        )

        assert result is not None
        mixed = next(
            profile
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
            if profile["source_sheet"] == "Mixed_Unknown_Columns"
        )
        self.assertEqual(
            mixed["column_mapping"]["Product ID"],
            "attributes.hardware.identifiers.product_id",
        )
        self.assertNotEqual(
            mixed["column_mapping"]["Product ID"],
            "Product",
        )
        unknown = {field["source_column"] for field in mixed["unknown_fields"]}
        self.assertTrue({"MysteryMetric77", "Raw Payload"} <= unknown)
        self.assertNotIn("Temp_C", unknown)
        inferred = {
            field["source_column"]: field
            for field in mixed["unknown_fields"]
        }
        self.assertEqual(inferred["MysteryMetric77"]["inferred_type"], "number")
        self.assertIn("unconfirmed", inferred["MysteryMetric77"]["inferred_meaning"])
        self.assertEqual(inferred["Raw Payload"]["inferred_type"], "json")
        self.assertIn("unknown", inferred["Raw Payload"]["inferred_meaning"])
        self.assertTrue(result["hardware_workbook_analysis"]["raw_values_preserved"])
        self.assertEqual(
            result["ingestion"]["sheets"][-2]["unknown_fields"],
            mixed["unknown_fields"],
        )

    def test_normalizes_sensor_telemetry_and_smbios_physical_vs_firmware(self):
        result = analyze_hardware_workbook(
            "HardwareAI_Phase1_System_Firmware_Test.xlsx",
            _phase_one_workbook(),
        )

        assert result is not None
        structures = {
            entry["structure_type"]: entry["classification"]
            for entry in result["hardware_workbook_analysis"]["smbios_structures"]
        }
        self.assertEqual(structures["0"], ["firmware_metadata"])
        self.assertEqual(structures["1"], ["physical_inventory"])
        physical_types = {
            item.get("structure_type")
            for item in result["classification"]["physical_hardware"]
        }
        firmware_types = {
            item.get("structure_type")
            for item in result["classification"]["firmware"]
        }
        self.assertIn("1", physical_types)
        self.assertIn("0", firmware_types)
        self.assertNotIn("0", physical_types)

        readings = result["hardware_workbook_analysis"]["sensor_readings"]
        self.assertEqual(len(readings), 6)
        ipmi_reading = next(item for item in readings if item["source_standard"] == "IPMI")
        self.assertEqual(ipmi_reading["sensor_id"], "0x01")
        self.assertEqual(ipmi_reading["lower_critical"], 5)
        self.assertEqual(ipmi_reading["upper_critical"], 95)
        self.assertEqual(ipmi_reading["unit"], "Cel")
        self.assertEqual(ipmi_reading["health"], "OK")
        self.assertEqual(ipmi_reading["owner"], "BMC")
        redfish_cpu_readings = [
            item
            for item in readings
            if item["source_standard"] == "Redfish"
            and item.get("sensor_id") == "CPU_Temp"
        ]
        self.assertEqual(len(redfish_cpu_readings), 2)
        self.assertEqual(
            {item["timestamp"] for item in redfish_cpu_readings},
            {"2026-11-28T08:00:00+07:00", "2026-11-28T08:01:00+07:00"},
        )
        profile_sensors = result["hardware_profile"]["recognized_sensors"]
        self.assertTrue({
            "ACPI_Devices", "Redfish_Thermal", "IPMI_Sensors"
        } <= {
            item["source_sheet"]
            for item in profile_sensors
            if item.get("source_sheet") is not None
        })
        self.assertTrue(all(
            item.get("raw_value") is not None
            and item.get("raw_unit") is not None
            for item in readings
        ))
        classification = result["classification"]
        self.assertTrue(classification["monitoring_protocols"])
        self.assertEqual(
            {item["source_sheet"] for item in classification["hardware_interfaces"]},
            {"ACPI_Devices", "CIM_Inventory"},
        )
        self.assertEqual(
            {item["source_sheet"] for item in classification["monitoring_protocols"]},
            {"Redfish_Thermal", "IPMI_Sensors"},
        )
        self.assertTrue(any(
            item["metric"] == "sensor:CPU Package"
            and item["point_count"] == 2
            for item in result["connectivity_time_series"]["series"]
        ))
        self.assertEqual(result["data_quality"]["quality_score"], 100)
        self.assertEqual(result["data_quality"]["invalid_rows"], 0)

    def test_single_timestamp_does_not_claim_available_time_series(self):
        result = analyze_connectivity_time_series(
            [
                (
                    "NVMe",
                    pd.DataFrame({
                        "Collected At": ["2026-11-29T08:00:00Z"],
                        "Namespace_Count_Reported": [2],
                    }),
                    {
                        "Collected At": "attributes.sensor.timestamp",
                        "Namespace_Count_Reported": (
                            "attributes.nvme.namespace_count_reported"
                        ),
                    },
                )
            ]
        )

        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["series_count"], 0)
        self.assertEqual(result["series"][0]["status"], "insufficient_data")

    def test_quality_report_counts_missing_invalid_duplicate_and_empty_rows(self):
        workbook_bytes = _phase_one_workbook()
        source = io.BytesIO(workbook_bytes)
        workbook = load_workbook(source)
        uefi = workbook["UEFI_Firmware"]
        uefi["E2"] = "maybe"
        uefi.insert_rows(3)
        acpi = workbook["ACPI_Devices"]
        acpi["G2"] = None
        ipmi = workbook["IPMI_Sensors"]
        ipmi.append([ipmi.cell(row=2, column=column).value for column in range(1, 11)])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "HardwareAI_Phase1_System_Firmware_Test.xlsx",
            output.getvalue(),
        )
        assert result is not None
        quality = result["data_quality"]
        self.assertGreaterEqual(quality["empty_rows"], 1)
        self.assertEqual(quality["duplicate_rows"], 1)
        self.assertEqual(quality["invalid_values"]["boot_related"], 1)
        self.assertEqual(quality["invalid_rows"], 1)
        self.assertEqual(quality["missing_values"]["notes"], 1)

    def test_phase_one_report_fails_when_a_criterion_is_missing(self):
        workbook = load_workbook(io.BytesIO(_phase_one_workbook()))
        workbook["Expected_Detection"].delete_rows(14)
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "HardwareAI_Phase1_System_Firmware_Test.xlsx",
            output.getvalue(),
        )
        assert result is not None
        report = result["hardware_workbook_analysis"]["phase1_test_report"]
        self.assertEqual(report["total_count"], 13)
        self.assertEqual(report["status"], "FAIL")
        missing = next(item for item in report["results"] if item["test_id"] == "T13")
        self.assertEqual(missing["status"], "FAIL")
        self.assertIn("row is missing", missing["evidence"])

    def test_bus_connectivity_workbook_is_ingested_and_classified(self):
        workbook = Workbook()
        pcie = workbook.active
        pcie.title = "PCIe_Inventory"
        pcie.append([
            "PCI Vendor ID",
            "PCI Device ID",
            "PCIe Generation",
            "PCIe Link Speed",
            "PCIe Lane Width",
        ])
        pcie.append(["0x8086", "0x1234", "Gen 4", "16 GT/s", 16])
        m2 = workbook.create_sheet("M2_NVMe")
        m2.append(["M.2 Key", "NVMe Controller ID", "NVMe Namespace ID", "NVMe NQN"])
        m2.append(["M", "1", "1", "nqn.example"])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "bus_connectivity.xlsx",
            output.getvalue(),
        )
        assert result is not None
        self.assertEqual(
            set(result["hardware_standards"]["detected_ids"]),
            {"PCI", "PCIE", "PCIE_M2", "NVME", "NVME_BASE"},
        )
        self.assertEqual(
            result["ingestion"]["sheets"][0]["role"],
            "hardware_bus",
        )
        self.assertTrue(result["classification"]["bus_connectivity"])
        self.assertEqual(
            {
                item["source_sheet"]
                for item in result["classification"]["bus_connectivity"]
            },
            {"PCIe_Inventory", "M2_NVMe"},
        )
        self.assertTrue(result["standards_detection"]["PCIe"]["detected"])
        self.assertTrue(result["standards_detection"]["PCIe_M.2"]["detected"])
        self.assertTrue(result["standards_detection"]["NVMe"]["detected"])
        mappings = {
            profile["source_sheet"]: profile["column_mapping"]
            for profile in result["hardware_workbook_analysis"]["sheet_profiles"]
        }
        self.assertEqual(
            mappings["PCIe_Inventory"]["PCIe Lane Width"],
            "attributes.pcie.lane_width",
        )
        self.assertEqual(
            mappings["M2_NVMe"]["NVMe Namespace ID"],
            "attributes.nvme.namespace_id",
        )

    def test_non_hardware_workbook_falls_back_to_existing_analysis(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Product", "Production", "Defects"])
        worksheet.append(["Widget", 100, 3])
        output = io.BytesIO()
        workbook.save(output)

        self.assertIsNone(
            analyze_hardware_workbook("production.xlsx", output.getvalue())
        )

    def test_hardware_standards_test_suite_executes_inputs_and_preserves_summary_sheet(self):
        workbook = Workbook()
        readme = workbook.active
        readme.title = "README"
        readme.append(["HardwareAI standards test suite"])

        cases = workbook.create_sheet("Group_8_Telemetry")
        cases.append([
            "Test_ID",
            "Test_Area",
            "Standard_or_Source",
            "Input_Format",
            "Raw_Input",
            "Expected_Detection",
            "Expected_Result",
        ])
        cases.append([
            "T08-001",
            "Telemetry",
            "OpenTelemetry",
            "JSON",
            '{"name":"system.cpu.utilization","value":0.42}',
            "OpenTelemetry CPU metric",
            "PASS",
        ])
        criteria = workbook.create_sheet("Expected_Detection")
        criteria.append(["Test_ID", "Expected_Detection"])
        criteria.append(["T08-001", "OpenTelemetry CPU metric"])
        workbook.create_sheet("11_Test_Summary")
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "HardwareAI_8_Standards_TestSuite.xlsx",
            output.getvalue(),
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["analysis_type"], "hardware_standards_test_suite")
        suite = result["hardware_workbook_analysis"]["test_suite"]
        self.assertEqual(suite["status"], "completed")
        self.assertEqual(suite["execution_status"], "completed")
        self.assertEqual(suite["test_case_count"], 1)
        self.assertEqual(suite["executed_count"], 1)
        self.assertEqual(suite["expected_detection_criteria_rows"], 1)
        self.assertEqual(
            suite["cases"][0]["raw_input"],
            '{"name":"system.cpu.utilization","value":0.42}',
        )
        self.assertEqual(suite["cases"][0]["execution_status"], "completed")
        self.assertEqual(suite["cases"][0]["evaluation"]["max_score"], 5)
        self.assertEqual(len(suite["cases"][0]["evaluation"]["checks"]), 5)
        self.assertEqual(result["data_quality"]["quality_status"], "not_assessed")
        self.assertEqual(result["data_quality"]["total_rows"], 0)
        summary_sheet = next(
            sheet
            for sheet in result["ingestion"]["sheets"]
            if sheet["name"] == "11_Test_Summary"
        )
        self.assertEqual(summary_sheet["role"], "test_summary")

    def test_inventory_workbook_exposes_mapped_evidence_and_status_findings(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "hardware_inventory"
        worksheet.append([
            "Asset ID", "Device Name", "CPU Model", "GPU Model",
            "CPU Cores", "CPU Threads", "GPU VRAM GB", "RAM Type",
            "RAM Capacity GB", "BIOS Version", "SMBIOS Version",
            "Storage Interface", "NVMe Version", "SMART Health Percent",
            "Firmware Status", "NVMe Critical Warning", "Disk Temperature C",
        ])
        for index, (firmware_status, warning, cores, threads) in enumerate(
            [
                ("Current", 0, 32, 64),
                ("Current", 0, 32, 64),
                ("Update Available", 0, 24, 32),
                ("Warning", 1, 12, 24),
                ("Current", 0, 16, 24),
            ],
            start=1,
        ):
            worksheet.append([
                f"HW-{index:03}",
                f"node-{index}",
                f"CPU Model {index}",
                f"GPU Model {index}",
                cores,
                threads,
                16 + index,
                "DDR5",
                256,
                "2.4.1",
                "3.6",
                "PCIe 4.0 x4",
                "2.0",
                100 - index,
                firmware_status,
                warning,
                50 + index,
            ])
        output = io.BytesIO()
        workbook.save(output)

        result = analyze_hardware_workbook(
            "inventory.xlsx",
            output.getvalue(),
        )

        assert result is not None
        mapping = result["hardware_profile"]["column_mapping"]
        self.assertEqual(mapping["BIOS Version"], "attributes.bios_version")
        self.assertEqual(mapping["SMBIOS Version"], "attributes.smbios_version")
        self.assertEqual(
            mapping["RAM Capacity GB"],
            "attributes.memory.system_capacity",
        )
        self.assertEqual(
            mapping["GPU VRAM GB"],
            "attributes.memory.vram_capacity",
        )
        self.assertNotIn(
            "SAS",
            result["hardware_standards"]["detected_ids"],
        )
        self.assertIn(
            "NVME",
            result["hardware_standards"]["detected_ids"],
        )
        self.assertIn(
            "NVME_BASE",
            result["hardware_standards"]["detected_ids"],
        )
        nvme_standard = next(
            item
            for item in result["hardware_standards"]["detected_standards"]
            if item["id"] == "NVME"
        )
        self.assertTrue(any(
            "NVMe Critical Warning" in item["matched_fields"]
            for item in nvme_standard["evidence"]
        ))
        self.assertFalse(any(
            "NVMe Version" in item["matched_fields"]
            for item in nvme_standard["evidence"]
        ))

        evidence = result["evidence"]
        evidence_ids = {item["evidence_id"] for item in evidence}
        self.assertTrue(evidence_ids)
        cpu_analysis = next(
            sheet["analysis"]
            for sheet in result["specialized_hardware_analysis"]["sheets"]
            if sheet["sheet_name"] == "hardware_inventory"
        )
        cpu = next(
            item
            for item in cpu_analysis["analyzers"]
            if item["analyzer_id"] == "cpu"
        )
        self.assertEqual(cpu["metrics"]["cpu_model"]["observation_count"], 5)
        self.assertFalse(any(
            item["id"] == "cpu_threads_below_cores"
            for item in cpu["findings"]
        ))
        self.assertTrue(
            all(
                item["evidence_id"] in evidence_ids
                for item in cpu["evidence"]
            )
        )
        findings = result["hardware_findings"]
        warning = next(
            item
            for item in findings
            if item.get("type") == "device_health_status"
        )
        self.assertEqual(warning["device_id"], "HW-004")
        self.assertTrue(set(warning["evidence_ids"]) <= evidence_ids)
        self.assertTrue(any(
            item.get("id") == "nvme_critical_warning_reported"
            for item in findings
        ))
        self.assertTrue(any(
            item.get("id") == "firmware_update_available"
            for item in findings
        ))
        self.assertTrue(result["recommendations"])
        health_score = result["advanced_hardware_intelligence"][
            "hardware_health_score"
        ]
        self.assertEqual(health_score["status"], "available")
        self.assertEqual(len(health_score["devices"]), 5)


if __name__ == "__main__":
    unittest.main()

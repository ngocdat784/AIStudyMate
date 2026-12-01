import unittest

from app.services.hardware_test_execution import (
    _actual_assessment,
    _normalized_measurements,
    _relationship_findings,
)


class HardwareTestExecutionTests(unittest.TestCase):
    def test_relationships_preserve_dotted_paths_and_detect_conflicts(self):
        payload = {
            "otel": {"host": "node-1"},
            "prometheus": {"host": "node-1"},
            "smbios": {"board_model": "Board-A"},
            "physical_probe": {"board_model": "Board-B"},
        }

        relationships, conflicts = _relationship_findings(payload)

        self.assertIn(
            {
                "relationship_type": "shared_explicit_identifier",
                "identifier": "node-1",
                "source_paths": ["otel", "prometheus"],
                "evidence": "Exact identifier value is present in multiple source objects.",
            },
            relationships,
        )
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["field"], "board_model")

    def test_null_json_input_is_unknown_but_parser_metadata_null_is_ignored(self):
        assessment, _, unknowns = _actual_assessment(
            '{"record":{"temperature":null}}',
            [],
            [("source_profile", None)],
            {"record": {"temperature": None}},
            [],
        )
        self.assertEqual(assessment, "UNKNOWN")
        self.assertTrue(unknowns)

        assessment, _, unknowns = _actual_assessment(
            '{"record":{"temperature":42}}',
            [{"source_profile": None}],
            [("source_profile", None), ("temperature", 42)],
            {"record": {"temperature": 42}},
            [],
        )
        self.assertEqual(assessment, "PASS")
        self.assertEqual(unknowns, [])

    def test_temperature_and_smart_counter_findings_use_row_context(self):
        records = [
            {"Sensor": "CPU", "Reading": 96, "Unit": "C"},
            {"Attribute": "Current_Pending_Sector", "Raw": 2},
        ]
        pairs = [
            ("Sensor", "CPU"),
            ("Reading", 96),
            ("Unit", "C"),
            ("Attribute", "Current_Pending_Sector"),
            ("Raw", 2),
        ]

        assessment, warnings, _ = _actual_assessment(
            "Sensor,Reading,Unit\nCPU,96,C\n"
            "Attribute,Raw\nCurrent_Pending_Sector,2",
            records,
            pairs,
            None,
            [],
        )

        self.assertEqual(assessment, "WARNING")
        self.assertIn("High reported temperature for cpu.", warnings)
        self.assertIn(
            "Non-zero SMART raw counter: current_pending_sector.",
            warnings,
        )

    def test_timestamped_cpu_utilization_is_reported_as_time_series(self):
        raw_input = (
            '{"otel":{"host":"node-1","cpu_utilization":0.83,'
            '"timestamp":"2026-12-01T10:00:00Z"},'
            '"prometheus":{"host":"node-1","cpu_utilization":0.87,'
            '"timestamp":"2026-12-01T10:00:01Z"}}'
        )
        payload = {
            "otel": {
                "host": "node-1",
                "cpu_utilization": 0.83,
                "timestamp": "2026-12-01T10:00:00Z",
            },
            "prometheus": {
                "host": "node-1",
                "cpu_utilization": 0.87,
                "timestamp": "2026-12-01T10:00:01Z",
            },
        }
        pairs = [
            ("otel.cpu_utilization", 0.83),
            ("prometheus.cpu_utilization", 0.87),
        ]

        assessment, warnings, _ = _actual_assessment(
            raw_input,
            [],
            pairs,
            payload,
            [],
        )

        self.assertEqual(assessment, "WARNING")
        self.assertTrue(any("time series" in warning for warning in warnings))

    def test_explicit_sibling_unit_is_preserved_in_normalization(self):
        measurements = _normalized_measurements(
            [{"Reading": 96, "Unit": "C"}],
            [("Reading", 96), ("Unit", "C")],
            "Sensor,Reading,Unit\nCPU,96,C",
        )

        self.assertTrue(
            any(
                item["raw_value"] == "96"
                and item["normalized_value"] == 96
                and item["normalized_unit"] == "Cel"
                for item in measurements
            )
        )


if __name__ == "__main__":
    unittest.main()

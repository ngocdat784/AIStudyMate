from fastapi.testclient import TestClient

from app.main import app
from auth_test_helpers import (
    clear_admin_auth_override,
    override_admin_auth,
)


def test_hardware_telemetry_dataset_ingest_and_analysis_are_independent():
    override_admin_auth()
    try:
        client = TestClient(app)
        created = client.post(
            "/api/hardware/telemetry/datasets",
            json={
                "name": "workstation telemetry",
                "timezone": "Asia/Ho_Chi_Minh",
                "sampling_interval_seconds": 60,
                "allowed_lateness_seconds": 30,
            },
        )
        assert created.status_code == 201
        dataset_id = created.json()["dataset_id"]
        assert created.json()["dataset_type"] == "hardware_telemetry"

        ingested = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            json={
                "records": [
                    {
                        "device_id": "HW-001",
                        "metric": "cpu_temperature",
                        "value": 86,
                        "unit": "F",
                        "observed_at": "2026-12-04T10:00:00+07:00",
                        "source": "sensor-agent",
                        "quality_status": "valid",
                    },
                    {
                        "device_id": "HW-001",
                        "metric": "cpu_temperature",
                        "value": 30,
                        "unit": "C",
                        "observed_at": "2026-12-04T10:01:00+07:00",
                        "source": "sensor-agent",
                        "quality_status": "valid",
                    },
                    {
                        "device_id": "HW-001",
                        "metric": "cpu_temperature",
                        "value": None,
                        "unit": "C",
                        "observed_at": "2026-12-04T10:02:00+07:00",
                        "source": "sensor-agent",
                        "quality_status": "not_measured",
                    },
                ]
            },
        )
        assert ingested.status_code == 201
        assert ingested.json()["ingested_count"] == 3

        result = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/analyze"
        )
        assert result.status_code == 200
        body = result.json()
        assert body["dataset_type"] == "hardware_telemetry"
        assert body["timezone"] == "Asia/Ho_Chi_Minh"
        assert body["record_count"] == 3
        assert body["quality_status_counts"]["not_measured"] == 1
        assert body["series"][0]["unit"] == "Cel"
        assert round(body["series"][0]["points"][0]["value"], 1) == 30.0
        assert body["series"][0]["point_count"] == 2
        assert body["analysis_history_id"]
        history = client.get(
            f"/api/history/{body['analysis_history_id']}"
        )
        assert history.status_code == 200
        assert history.json()["analysis_type"] == "hardware_telemetry"
        assert history.json()["dataset_id"] == dataset_id
        assert history.json()["result_data"]["analysis_type"] == (
            history.json()["analysis_type"]
        )

        listed = client.get("/api/hardware/telemetry/datasets")
        assert listed.status_code == 200
        assert listed.json()["items"][0]["dataset_id"] == dataset_id
    finally:
        clear_admin_auth_override()


def test_hardware_telemetry_rejects_timezone_naive_observation():
    override_admin_auth()
    try:
        client = TestClient(app)
        created = client.post(
            "/api/hardware/telemetry/datasets",
            json={"name": "strict timestamps"},
        )
        dataset_id = created.json()["dataset_id"]
        response = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            json={
                "records": [{
                    "device_id": "HW-001",
                    "metric": "cpu_temperature",
                    "value": 50,
                    "unit": "C",
                    "observed_at": "2026-12-04T10:00:00",
                }]
            },
        )
        assert response.status_code == 422
        assert "timezone" in response.text
    finally:
        clear_admin_auth_override()

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.monitoring import AlertUser
from app.services.monitoring_auth import get_current_user
from auth_test_helpers import (
    clear_admin_auth_override,
    override_admin_auth,
)


def _create_dataset(client: TestClient, **overrides) -> dict:
    payload = {
        "name": "workstation telemetry",
        "timezone": "Asia/Ho_Chi_Minh",
        "sampling_interval_seconds": 60,
        "allowed_lateness_seconds": 30,
    }
    payload.update(overrides)
    response = client.post("/api/hardware/telemetry/datasets", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _telemetry_record(
    *,
    observed_at: datetime,
    value: float | None,
    unit: str,
    metric: str = "cpu_temperature",
    quality_status: str = "valid",
) -> dict:
    return {
        "device_id": "HW-001",
        "metric": metric,
        "value": value,
        "unit": unit,
        "observed_at": observed_at.isoformat(),
        "quality_status": quality_status,
    }


def test_hardware_telemetry_dataset_ingest_and_analysis_are_independent():
    override_admin_auth()
    try:
        client = TestClient(app)
        created = _create_dataset(client)
        dataset_id = created["dataset_id"]
        assert created["dataset_type"] == "hardware_telemetry"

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


def test_hardware_telemetry_api_normalizes_units_and_excludes_conflicting_duplicates():
    override_admin_auth()
    try:
        client = TestClient(app)
        dataset = _create_dataset(client, sampling_interval_seconds=60)
        dataset_id = dataset["dataset_id"]
        start = datetime(2026, 12, 4, 10, tzinfo=timezone(timedelta(hours=7)))
        records = [
            _telemetry_record(
                observed_at=start,
                value=86,
                unit="F",
            ),
            _telemetry_record(
                observed_at=start.astimezone(timezone.utc),
                value=30,
                unit="C",
            ),
            _telemetry_record(
                observed_at=start + timedelta(minutes=2),
                value=32,
                unit="C",
            ),
            _telemetry_record(
                observed_at=start,
                value=85,
                unit="C",
                metric="gpu_temperature",
            ),
            _telemetry_record(
                observed_at=start.astimezone(timezone.utc),
                value=90,
                unit="C",
                metric="gpu_temperature",
            ),
        ]

        ingested = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            json={"records": records},
        )
        assert ingested.status_code == 201, ingested.text
        assert ingested.json()["record_count"] == 5

        result = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/analyze"
        )
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["duplicate_record_count"] == 2
        assert body["conflicting_duplicate_group_count"] == 1
        assert body["missing_interval_count"] == 1
        assert body["usable_series_count"] == 1

        cpu_series = body["series"][0]
        assert cpu_series["metric"] == "cpu_temperature"
        assert cpu_series["unit"] == "Cel"
        assert cpu_series["point_count"] == 2
        assert cpu_series["points"][0]["value"] == pytest.approx(30)
        assert cpu_series["points"][1]["value"] == pytest.approx(32)
    finally:
        clear_admin_auth_override()


@pytest.mark.parametrize(
    ("payload", "message_fragment"),
    [
        ({"name": "bad timezone", "timezone": "Mars/Olympus"}, "IANA timezone"),
        ({"name": "   "}, "must not be blank"),
    ],
)
def test_hardware_telemetry_rejects_invalid_dataset_metadata(payload, message_fragment):
    override_admin_auth()
    try:
        client = TestClient(app)
        response = client.post(
            "/api/hardware/telemetry/datasets",
            json=payload,
        )
        assert response.status_code == 422
        assert message_fragment in response.text
    finally:
        clear_admin_auth_override()


@pytest.mark.parametrize(
    "record",
    [
        {
            "device_id": "HW-001",
            "metric": "cpu_temperature",
            "value": None,
            "unit": "C",
            "observed_at": "2026-12-04T10:00:00+07:00",
        },
        {
            "device_id": "HW-001",
            "metric": "cpu_temperature",
            "value": 0,
            "unit": "C",
            "observed_at": "2026-12-04T10:00:00+07:00",
            "quality_status": "not_measured",
        },
        {
            "device_id": "HW-001",
            "metric": "cpu_temperature",
            "value": 50,
            "unit": "C",
            "observed_at": "2026-12-04T10:00:00+07:00",
            "ingested_at": "2026-12-04T10:00:00+07:00",
        },
    ],
)
def test_hardware_telemetry_rejects_invalid_or_client_controlled_records(record):
    override_admin_auth()
    try:
        client = TestClient(app)
        dataset = _create_dataset(client)
        response = client.post(
            f"/api/hardware/telemetry/datasets/{dataset['dataset_id']}/records",
            json={"records": [record]},
        )
        assert response.status_code == 422
    finally:
        clear_admin_auth_override()


def test_hardware_telemetry_listing_paginates_and_hides_other_users_datasets():
    override_admin_auth()
    try:
        client = TestClient(app)
        older = _create_dataset(client, name="older dataset")
        newer = _create_dataset(client, name="newer dataset")

        page_one = client.get(
            "/api/hardware/telemetry/datasets",
            params={"page": 1, "page_size": 1},
        )
        assert page_one.status_code == 200, page_one.text
        assert page_one.json()["pagination"] == {
            "page": 1,
            "page_size": 1,
            "total": 2,
            "total_pages": 2,
        }
        page_one_ids = {
            item["dataset_id"] for item in page_one.json()["items"]
        }
        assert page_one_ids in (
            {older["dataset_id"]},
            {newer["dataset_id"]},
        )
        page_two = client.get(
            "/api/hardware/telemetry/datasets",
            params={"page": 2, "page_size": 1},
        )
        assert page_two.status_code == 200, page_two.text
        page_two_ids = {
            item["dataset_id"] for item in page_two.json()["items"]
        }
        assert page_one_ids.isdisjoint(page_two_ids)
        assert page_one_ids | page_two_ids == {
            older["dataset_id"],
            newer["dataset_id"],
        }

        detail = client.get(f"/api/hardware/telemetry/datasets/{older['dataset_id']}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["dataset_id"] == older["dataset_id"]

        app.dependency_overrides[get_current_user] = lambda: AlertUser(
            id=2,
            email="telemetry-operator@example.test",
            display_name="Telemetry Operator",
            password_hash="test-only",
            role="operator",
            is_active=True,
            account_status="active",
        )
        hidden = client.get(
            f"/api/hardware/telemetry/datasets/{older['dataset_id']}"
        )
        assert hidden.status_code == 404
        own_list = client.get("/api/hardware/telemetry/datasets")
        assert own_list.status_code == 200, own_list.text
        assert own_list.json()["items"] == []
    finally:
        clear_admin_auth_override()


def test_hardware_telemetry_records_get_is_paginated_and_owner_scoped():
    override_admin_auth()
    try:
        client = TestClient(app)
        dataset = _create_dataset(client)
        dataset_id = dataset["dataset_id"]
        start = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
        ingested = client.post(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            json={
                "records": [
                    _telemetry_record(
                        observed_at=start,
                        value=86,
                        unit="F",
                    ),
                    _telemetry_record(
                        observed_at=start + timedelta(minutes=1),
                        value=30,
                        unit="C",
                    ),
                ]
            },
        )
        assert ingested.status_code == 201, ingested.text

        first_page = client.get(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            params={"page": 1, "page_size": 1},
        )
        assert first_page.status_code == 200, first_page.text
        first_body = first_page.json()
        assert first_body["dataset_id"] == dataset_id
        assert first_body["dataset_type"] == "hardware_telemetry"
        assert first_body["pagination"] == {
            "page": 1,
            "page_size": 1,
            "total": 2,
            "total_pages": 2,
        }
        assert len(first_body["items"]) == 1
        assert first_body["items"][0]["value"] == 86
        assert first_body["items"][0]["unit"] == "F"
        assert first_body["items"][0]["normalized_unit"] == "Cel"

        second_page = client.get(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records",
            params={"page": 2, "page_size": 1},
        )
        assert second_page.status_code == 200, second_page.text
        assert second_page.json()["items"][0]["value"] == 30

        app.dependency_overrides[get_current_user] = lambda: AlertUser(
            id=2,
            email="telemetry-operator@example.test",
            display_name="Telemetry Operator",
            password_hash="test-only",
            role="operator",
            is_active=True,
            account_status="active",
        )
        hidden = client.get(
            f"/api/hardware/telemetry/datasets/{dataset_id}/records"
        )
        assert hidden.status_code == 404
    finally:
        clear_admin_auth_override()


def test_hardware_telemetry_rejects_timezone_naive_observation():
    override_admin_auth()
    try:
        client = TestClient(app)
        dataset = _create_dataset(
            client,
            name="strict timestamps",
            sampling_interval_seconds=None,
        )
        response = client.post(
            f"/api/hardware/telemetry/datasets/{dataset['dataset_id']}/records",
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

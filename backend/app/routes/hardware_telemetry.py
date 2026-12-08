from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.hardware_telemetry import (
    HardwareTelemetryDataset,
    HardwareTelemetryRecord,
)
from app.models.monitoring import AlertUser
from app.services.analysis_history_service import create_analysis_history
from app.services.hardware_measurement_intelligence import normalize_measurement
from app.services.hardware_temporal_intelligence import analyze_hardware_telemetry
from app.services.monitoring_auth import get_current_user, require_roles
from app.services.api_rate_limit import rate_limit_dependency


router = APIRouter(
    prefix="/api/hardware/telemetry/datasets",
    tags=["HardwareAI - Hardware Telemetry"],
    dependencies=[Depends(require_roles("admin", "operator"))],
)
_MAX_RECORDS_PER_INGEST = 5000
_MAX_DATASET_RECORDS = 100_000


class HardwareTelemetryDatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    sampling_interval_seconds: int | None = Field(default=None, gt=0)
    allowed_lateness_seconds: int = Field(default=0, ge=0, le=31_536_000)
    source: str = Field(default="api_ingest", min_length=1, max_length=120)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("timezone must be a recognized IANA timezone.") from error
        return value

    @field_validator("name", "source")
    @classmethod
    def strip_dataset_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value must not be blank.")
        return normalized


class HardwareTelemetryRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=160)
    metric: str = Field(min_length=1, max_length=160, pattern=r"^[a-z][a-z0-9_.-]*$")
    value: float | None
    unit: str = Field(min_length=1, max_length=40)
    observed_at: datetime
    source: str | None = Field(default=None, min_length=1, max_length=120)
    quality_status: Literal[
        "valid",
        "unknown",
        "invalid",
        "not_measured",
        "not_applicable",
    ] = "valid"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("value")
    @classmethod
    def finite_value(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("value must be finite.")
        return value

    @field_validator("device_id", "unit")
    @classmethod
    def strip_record_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value must not be blank.")
        return normalized

    @field_validator("source")
    @classmethod
    def strip_optional_source(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("source must not be blank.")
        return normalized

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include an explicit timezone offset.")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_quality_value(self):
        if self.quality_status == "valid" and self.value is None:
            raise ValueError("A valid telemetry reading requires a numeric value.")
        if self.quality_status in {"not_measured", "not_applicable"} and self.value is not None:
            raise ValueError(
                "not_measured and not_applicable readings must have a null value."
            )
        return self


class HardwareTelemetryBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    records: list[HardwareTelemetryRecordInput] = Field(
        min_length=1,
        max_length=_MAX_RECORDS_PER_INGEST,
    )


def _visible_dataset(
    db: Session,
    dataset_id: str,
    user: AlertUser,
) -> HardwareTelemetryDataset:
    dataset = db.get(HardwareTelemetryDataset, dataset_id)
    if dataset is None or (
        user.role != "admin" and dataset.owner_user_id != user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy hardware telemetry dataset.",
        )
    return dataset


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _dataset_json(dataset: HardwareTelemetryDataset, record_count: int) -> dict[str, Any]:
    created_at = dataset.created_at
    if created_at is not None:
        created_at = _as_utc(created_at).isoformat()
    return {
        "dataset_id": dataset.id,
        "name": dataset.name,
        "dataset_type": "hardware_telemetry",
        "timezone": dataset.timezone,
        "sampling_interval_seconds": dataset.sampling_interval_seconds,
        "allowed_lateness_seconds": dataset.allowed_lateness_seconds,
        "source": dataset.source,
        "record_count": record_count,
        "created_at": created_at,
    }


def _dimension_for_metric(metric: str) -> str | None:
    metric = metric.casefold()
    if "temperature" in metric or metric.endswith(".temp"):
        return "temperature"
    if "voltage" in metric:
        return "voltage"
    if "fan_speed" in metric or "pump_speed" in metric:
        return "rotation"
    if "power" in metric or "watt" in metric:
        return "power"
    if "frequency" in metric or "clock" in metric:
        return "frequency"
    if (
        "capacity" in metric
        or metric.endswith(".used")
        or metric.endswith("_used")
    ):
        return "information"
    return None


def _record_json(record: HardwareTelemetryRecord) -> dict[str, Any]:
    observed_at = _as_utc(record.observed_at).isoformat()
    ingested_at = _as_utc(record.ingested_at).isoformat()
    return {
        "id": record.id,
        "device_id": record.device_id,
        "metric": record.metric,
        "value": record.value,
        "unit": record.unit,
        "normalized_value": record.normalized_value,
        "normalized_unit": record.normalized_unit,
        "conversion_metadata": record.conversion_metadata,
        "observed_at": observed_at,
        "ingested_at": ingested_at,
        "source": record.source,
        "quality_status": record.quality_status,
        "metadata": record.metadata_json,
    }


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
)
def create_hardware_telemetry_dataset(
    payload: HardwareTelemetryDatasetCreate,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataset = HardwareTelemetryDataset(
        id=str(uuid4()),
        owner_user_id=user.id,
        name=payload.name.strip(),
        timezone=payload.timezone,
        sampling_interval_seconds=payload.sampling_interval_seconds,
        allowed_lateness_seconds=payload.allowed_lateness_seconds,
        source=payload.source.strip(),
    )
    db.add(dataset)
    db.commit()
    db.refresh(dataset)
    return _dataset_json(dataset, 0)


@router.get("")
def list_hardware_telemetry_datasets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    statement = select(HardwareTelemetryDataset)
    count_statement = select(func.count()).select_from(HardwareTelemetryDataset)
    if user.role != "admin":
        statement = statement.where(
            HardwareTelemetryDataset.owner_user_id == user.id
        )
        count_statement = count_statement.where(
            HardwareTelemetryDataset.owner_user_id == user.id
        )
    total = db.scalar(count_statement) or 0
    datasets = db.scalars(
        statement.order_by(HardwareTelemetryDataset.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for dataset in datasets:
        record_count = db.scalar(
            select(func.count()).select_from(HardwareTelemetryRecord).where(
                HardwareTelemetryRecord.dataset_id == dataset.id
            )
        ) or 0
        items.append(_dataset_json(dataset, record_count))
    return {
        "items": items,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": (total + page_size - 1) // page_size,
        },
    }


@router.get("/{dataset_id}")
def get_hardware_telemetry_dataset(
    dataset_id: str,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataset = _visible_dataset(db, dataset_id, user)
    record_count = db.scalar(
        select(func.count()).select_from(HardwareTelemetryRecord).where(
            HardwareTelemetryRecord.dataset_id == dataset.id
        )
    ) or 0
    return _dataset_json(dataset, record_count)


@router.get("/{dataset_id}/records")
def list_hardware_telemetry_records(
    dataset_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataset = _visible_dataset(db, dataset_id, user)
    records_statement = (
        select(HardwareTelemetryRecord)
        .where(HardwareTelemetryRecord.dataset_id == dataset.id)
        .order_by(
            HardwareTelemetryRecord.observed_at,
            HardwareTelemetryRecord.id,
        )
    )
    total = db.scalar(
        select(func.count())
        .select_from(HardwareTelemetryRecord)
        .where(HardwareTelemetryRecord.dataset_id == dataset.id)
    ) or 0
    records = db.scalars(
        records_statement
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "dataset_id": dataset.id,
        "dataset_type": "hardware_telemetry",
        "items": [_record_json(record) for record in records],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": (total + page_size - 1) // page_size,
        },
    }


@router.post(
    "/{dataset_id}/records",
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-telemetry-ingest",
                limit=60,
                window_seconds=60,
            )
        )
    ],
)
def ingest_hardware_telemetry_records(
    dataset_id: str,
    payload: HardwareTelemetryBatch,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataset = _visible_dataset(db, dataset_id, user)
    current_count = db.scalar(
        select(func.count()).select_from(HardwareTelemetryRecord).where(
            HardwareTelemetryRecord.dataset_id == dataset.id
        )
    ) or 0
    if current_count + len(payload.records) > _MAX_DATASET_RECORDS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Dataset tối đa {_MAX_DATASET_RECORDS} records.",
        )

    ingested_at = datetime.now(timezone.utc)
    records = []
    for item in payload.records:
        measurement = normalize_measurement(
            item.value,
            item.unit,
            expected_dimension=_dimension_for_metric(item.metric),
        ) if item.value is not None else {
            "normalized_value": None,
            "normalized_unit": None,
            "conversion_applied": False,
            "conversion_method": None,
            "conversion_rule_id": None,
            "conversion_rule_version": None,
            "unit_compatibility": "unknown",
            "status": "not_measured",
        }
        records.append(HardwareTelemetryRecord(
            dataset_id=dataset.id,
            device_id=item.device_id.strip(),
            metric=item.metric,
            value=item.value,
            unit=item.unit.strip(),
            normalized_value=measurement.get("normalized_value"),
            normalized_unit=measurement.get("normalized_unit"),
            conversion_metadata={
                "conversion_applied": measurement.get("conversion_applied", False),
                "conversion_method": measurement.get("conversion_method"),
                "conversion_rule_id": measurement.get("conversion_rule_id"),
                "conversion_rule_version": measurement.get(
                    "conversion_rule_version"
                ),
                "unit_compatibility": measurement.get("unit_compatibility"),
                "status": measurement.get("status"),
            },
            observed_at=item.observed_at,
            ingested_at=ingested_at,
            source=(item.source or dataset.source).strip(),
            quality_status=item.quality_status,
            metadata_json=item.metadata,
        ))
    db.add_all(records)
    db.commit()
    return {
        "dataset_id": dataset.id,
        "dataset_type": "hardware_telemetry",
        "ingested_count": len(records),
        "record_count": current_count + len(records),
        "ingested_at": ingested_at.isoformat(),
    }


@router.post("/{dataset_id}/analyze")
def analyze_hardware_telemetry_dataset(
    dataset_id: str,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataset = _visible_dataset(db, dataset_id, user)
    records = db.scalars(
        select(HardwareTelemetryRecord)
        .where(HardwareTelemetryRecord.dataset_id == dataset.id)
        .order_by(
            HardwareTelemetryRecord.ingested_at,
            HardwareTelemetryRecord.id,
        )
    ).all()
    result = analyze_hardware_telemetry(
        [_record_json(record) for record in records],
        timezone_name=dataset.timezone,
        sampling_interval_seconds=dataset.sampling_interval_seconds,
        allowed_lateness_seconds=dataset.allowed_lateness_seconds,
    )
    result["dataset_id"] = dataset.id
    result["source_dataset_type"] = "hardware_telemetry"
    history = create_analysis_history(
        db,
        analysis_type="hardware_telemetry",
        title=f"Hardware telemetry: {dataset.name}",
        result_data=result,
        creator_user_id=user.id,
        dataset_id=dataset.id,
        algorithm_version=(
            "hardware-temporal-"
            f"{result['analyzer_version']}"
        ),
    )
    result["analysis_history_id"] = history.id
    return result

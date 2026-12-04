"""add isolated hardware telemetry datasets

Revision ID: c41a7b92d1e6
Revises: f13a9d8c2e41
Create Date: 2026-12-04 21:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c41a7b92d1e6"
down_revision: Union[str, Sequence[str], None] = "a61b7c9d2e43"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "hardware_telemetry_datasets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("timezone", sa.String(length=80), nullable=False),
        sa.Column("sampling_interval_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "allowed_lateness_seconds",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "source",
            sa.String(length=120),
            server_default=sa.text("'api_ingest'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["alert_users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_hardware_telemetry_datasets_owner_user_id",
        "hardware_telemetry_datasets",
        ["owner_user_id"],
    )
    op.create_index(
        "ix_hardware_telemetry_datasets_owner_created",
        "hardware_telemetry_datasets",
        ["owner_user_id", "created_at"],
    )
    op.create_table(
        "hardware_telemetry_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("device_id", sa.String(length=160), nullable=False),
        sa.Column("metric", sa.String(length=160), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("normalized_value", sa.Float(), nullable=True),
        sa.Column("normalized_unit", sa.String(length=40), nullable=True),
        sa.Column("conversion_metadata", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("quality_status", sa.String(length=24), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["hardware_telemetry_datasets.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_hardware_telemetry_records_dataset_observed",
        "hardware_telemetry_records",
        ["dataset_id", "observed_at"],
    )
    op.create_index(
        "ix_hardware_telemetry_records_dataset_metric",
        "hardware_telemetry_records",
        ["dataset_id", "device_id", "metric"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_hardware_telemetry_records_dataset_metric",
        table_name="hardware_telemetry_records",
    )
    op.drop_index(
        "ix_hardware_telemetry_records_dataset_observed",
        table_name="hardware_telemetry_records",
    )
    op.drop_table("hardware_telemetry_records")
    op.drop_index(
        "ix_hardware_telemetry_datasets_owner_created",
        table_name="hardware_telemetry_datasets",
    )
    op.drop_index(
        "ix_hardware_telemetry_datasets_owner_user_id",
        table_name="hardware_telemetry_datasets",
    )
    op.drop_table("hardware_telemetry_datasets")

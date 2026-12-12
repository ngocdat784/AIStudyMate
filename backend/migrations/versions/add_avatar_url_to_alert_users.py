"""add avatar_url to alert_users

Revision ID: add_avatar_url_to_alert_users
Revises: e35a8c21f6b0
Create Date: 2026-12-12 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "add_avatar_url_to_alert_users"
down_revision: Union[str, Sequence[str], None] = "c41a7b92d1e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "alert_users",
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("alert_users", "avatar_url")

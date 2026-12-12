"""alter avatar_url column to text

Revision ID: alter_avatar_url_to_text
Revises: add_avatar_url_to_alert_users
Create Date: 2026-12-12 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "alter_avatar_url_to_text"
down_revision: Union[str, Sequence[str], None] = "add_avatar_url_to_alert_users"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "alert_users",
        "avatar_url",
        type_=sa.Text(),
        existing_type=sa.String(length=500),
        existing_nullable=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        "alert_users",
        "avatar_url",
        type_=sa.String(length=500),
        existing_type=sa.Text(),
        existing_nullable=True,
    )

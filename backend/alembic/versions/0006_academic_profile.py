"""Store academic affiliation without assuming it for existing accounts."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("university", sa.String(20), nullable=True))
    op.add_column("user_profiles", sa.Column("university_name", sa.String(120), nullable=True))
    op.add_column("user_profiles", sa.Column("faculty", sa.String(30), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "faculty")
    op.drop_column("user_profiles", "university_name")
    op.drop_column("user_profiles", "university")

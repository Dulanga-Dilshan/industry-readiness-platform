"""Store CV metadata for each user."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_cvs",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_user_cvs_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_cvs")),
    )
    op.create_index("ix_user_cvs_user_id", "user_cvs", ["user_id"])


def downgrade() -> None:
    op.drop_table("user_cvs")

"""community topics and replies, users.display_name

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Public name for Community posts. Add as nullable, fill existing accounts with a random
    # name (nothing derived from the email or user id), then require it.
    op.add_column("users", sa.Column("display_name", sa.String(length=40), nullable=True))
    op.execute(
        "UPDATE users SET display_name = "
        "'member-' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 8)"
    )
    op.alter_column("users", "display_name", existing_type=sa.String(length=40), nullable=False)

    op.create_table(
        "community_topics",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("author_id", sa.String(length=36), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("reply_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        # Written out (not imported) so that later code changes cannot rewrite this migration.
        sa.CheckConstraint(
            "category IN ('Software Engineering', 'DevOps/Cloud', 'Cybersecurity', "
            "'Networking', 'Data/AI', 'Systems/Low-Level')",
            name=op.f("ck_community_topics_category"),
        ),
        sa.CheckConstraint("trim(title) <> ''", name=op.f("ck_community_topics_title_not_blank")),
        sa.CheckConstraint(
            "trim(body) <> '' AND length(body) <= 5000", name=op.f("ck_community_topics_body")
        ),
        sa.CheckConstraint("reply_count >= 0", name=op.f("ck_community_topics_reply_count")),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"],
            name=op.f("fk_community_topics_author_id_users"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_community_topics")),
    )
    op.create_index("ix_community_topics_latest", "community_topics",
                    [sa.text("last_activity_at DESC"), "id"])
    op.create_index("ix_community_topics_category", "community_topics",
                    ["category", sa.text("last_activity_at DESC"), "id"])
    op.create_index("ix_community_topics_popular", "community_topics",
                    [sa.text("reply_count DESC"), sa.text("last_activity_at DESC"), "id"])
    op.create_index("ix_community_topics_unanswered", "community_topics",
                    [sa.text("created_at DESC"), "id"],
                    postgresql_where=sa.text("reply_count = 0"))
    op.create_index("ix_community_topics_author_id", "community_topics", ["author_id"])

    op.create_table(
        "community_replies",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("topic_id", sa.String(length=36), nullable=False),
        sa.Column("author_id", sa.String(length=36), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "trim(body) <> '' AND length(body) <= 3000", name=op.f("ck_community_replies_body")
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"], ["community_topics.id"],
            name=op.f("fk_community_replies_topic_id_community_topics"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"],
            name=op.f("fk_community_replies_author_id_users"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_community_replies")),
    )
    op.create_index("ix_community_replies_topic", "community_replies",
                    ["topic_id", "created_at", "id"])
    op.create_index("ix_community_replies_author_id", "community_replies", ["author_id"])


def downgrade() -> None:
    op.drop_table("community_replies")
    op.drop_table("community_topics")
    op.drop_column("users", "display_name")

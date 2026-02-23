"""Add persistent speaker profile and session speaker tables

Revision ID: 0004_add_persistent_speakers
Revises: 0003_add_speakers_to_transcripts
Create Date: 2026-02-23
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0004_add_persistent_speakers"
down_revision = "0003_add_speakers_to_transcripts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "speaker_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("embedding_json", sa.JSON(), nullable=False),
        sa.Column("sample_clip_path", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_speaker_profiles_user_id"), "speaker_profiles", ["user_id"], unique=False)

    op.create_table(
        "session_speakers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=True),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("embedding_json", sa.JSON(), nullable=False),
        sa.Column("clip_path", sa.String(length=512), nullable=True),
        sa.Column("total_speech_sec", sa.Float(), nullable=False),
        sa.Column("segments_count", sa.Integer(), nullable=False),
        sa.Column("match_similarity", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["speaker_profiles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_session_speakers_profile_id"), "session_speakers", ["profile_id"], unique=False)
    op.create_index(op.f("ix_session_speakers_session_id"), "session_speakers", ["session_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_session_speakers_session_id"), table_name="session_speakers")
    op.drop_index(op.f("ix_session_speakers_profile_id"), table_name="session_speakers")
    op.drop_table("session_speakers")

    op.drop_index(op.f("ix_speaker_profiles_user_id"), table_name="speaker_profiles")
    op.drop_table("speaker_profiles")

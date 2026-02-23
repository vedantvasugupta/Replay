from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base


class SessionSpeaker(Base):
    __tablename__ = "session_speakers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("speaker_profiles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding_json: Mapped[list[float]] = mapped_column(JSON, nullable=False)
    clip_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    total_speech_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    segments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    match_similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    session: Mapped["Session"] = relationship("Session", back_populates="session_speakers")
    profile: Mapped["SpeakerProfile"] = relationship("SpeakerProfile", back_populates="session_speakers")

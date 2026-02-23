from __future__ import annotations

from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.audio_asset import AudioAsset
from ..models.session import Session
from ..models.enums import SessionStatus
from ..models.session_speaker import SessionSpeaker
from ..schemas.session import (
    RenameSpeakerRequest,
    SessionDetail,
    SessionListItem,
    SessionMeta,
    SessionSpeakerRead,
    SummaryRead,
    TranscriptRead,
    TranscriptSegment,
)
from .storage_service import StorageService


class SessionService:
    async def list_sessions(self, db: AsyncSession, user_id: int) -> list[SessionListItem]:
        stmt = (
            select(Session)
            .where(Session.user_id == user_id)
            .order_by(Session.created_at.desc())
        )
        result = await db.execute(stmt)
        sessions = result.scalars().all()
        return [SessionListItem.model_validate(session) for session in sessions]

    async def create_session(self, db: AsyncSession, user_id: int, asset: AudioAsset, duration: int | None, title: str | None) -> Session:
        session = Session(
            user_id=user_id,
            audio_asset_id=asset.id,
            status=SessionStatus.processing,
            duration_sec=duration,
            title=title or datetime.now(timezone.utc).strftime("Session %Y-%m-%d %H:%M"),
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)
        return session

    async def get_detail(self, db: AsyncSession, user_id: int, session_id: int) -> SessionDetail:
        stmt = (
            select(Session)
            .where(Session.id == session_id, Session.user_id == user_id)
            .options(
                selectinload(Session.transcript),
                selectinload(Session.summary),
                selectinload(Session.session_speakers).selectinload(SessionSpeaker.profile),
            )
        )
        session_obj = await db.scalar(stmt)
        if not session_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

        meta = SessionMeta.model_validate(session_obj)
        transcript = None
        if session_obj.transcript:
            segments = [TranscriptSegment(**segment) for segment in session_obj.transcript.segments_json]
            transcript = TranscriptRead(text=session_obj.transcript.text, segments=segments)
        summary = (
            SummaryRead(
                summary=session_obj.summary.summary,
                action_items=session_obj.summary.action_items_json,
                timeline=session_obj.summary.timeline_json,
                decisions=session_obj.summary.decisions_json,
            )
            if session_obj.summary
            else None
        )
        speakers = [self._to_speaker_read(item) for item in session_obj.session_speakers]
        return SessionDetail(meta=meta, transcript=transcript, summary=summary, speakers=speakers)

    async def list_speakers(self, db: AsyncSession, user_id: int, session_id: int) -> list[SessionSpeakerRead]:
        stmt = (
            select(Session)
            .where(Session.id == session_id, Session.user_id == user_id)
            .options(selectinload(Session.session_speakers).selectinload(SessionSpeaker.profile))
        )
        session_obj = await db.scalar(stmt)
        if not session_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        return [self._to_speaker_read(item) for item in session_obj.session_speakers]

    async def rename_speaker(
        self,
        db: AsyncSession,
        user_id: int,
        session_id: int,
        speaker_id: int,
        payload: RenameSpeakerRequest,
    ) -> SessionSpeakerRead:
        stmt = (
            select(SessionSpeaker)
            .join(Session, Session.id == SessionSpeaker.session_id)
            .where(
                SessionSpeaker.id == speaker_id,
                SessionSpeaker.session_id == session_id,
                Session.user_id == user_id,
            )
            .options(selectinload(SessionSpeaker.profile))
        )
        speaker = await db.scalar(stmt)
        if not speaker:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker not found")

        speaker.display_name = payload.name
        if payload.persist and speaker.profile:
            speaker.profile.name = payload.name

            all_stmt = (
                select(SessionSpeaker)
                .join(Session, Session.id == SessionSpeaker.session_id)
                .where(SessionSpeaker.profile_id == speaker.profile_id, Session.user_id == user_id)
            )
            all_records = (await db.execute(all_stmt)).scalars().all()
            for item in all_records:
                item.display_name = payload.name
                db.add(item)
            db.add(speaker.profile)

        db.add(speaker)
        await db.commit()
        await db.refresh(speaker, attribute_names=["profile"])
        return self._to_speaker_read(speaker)

    async def update_title(self, db: AsyncSession, user_id: int, session_id: int, new_title: str) -> None:
        """Update session title."""
        stmt = select(Session).where(Session.id == session_id, Session.user_id == user_id)
        session_obj = await db.scalar(stmt)
        if not session_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

        session_obj.title = new_title
        db.add(session_obj)
        await db.commit()

    async def delete_session(
        self,
        db: AsyncSession,
        user_id: int,
        session_id: int,
        jobs_service: "JobsService",
        storage_service: StorageService,
    ) -> None:
        """Delete a session, cancel any processing jobs, and remove audio file."""
        # Load session with audio asset relationship
        stmt = (
            select(Session)
            .where(Session.id == session_id, Session.user_id == user_id)
            .options(selectinload(Session.audio_asset))
        )
        session_obj = await db.scalar(stmt)
        if not session_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

        # Cancel any pending/processing jobs
        await jobs_service.cancel_session_jobs(db, session_id)

        # Delete audio file from storage if it exists
        if session_obj.audio_asset and session_obj.audio_asset.path:
            audio_path = storage_service.resolve_asset_path(session_obj.audio_asset)
            try:
                if audio_path.exists():
                    audio_path.unlink()
            except Exception:
                pass  # Continue with deletion even if file removal fails

        # Delete the session (cascades to transcript, summary, messages)
        await db.delete(session_obj)
        await db.commit()

    def _to_speaker_read(self, speaker: SessionSpeaker) -> SessionSpeakerRead:
        profile_name = speaker.profile.name if speaker.profile else None
        return SessionSpeakerRead(
            id=speaker.id,
            label=speaker.label,
            display_name=speaker.display_name,
            profile_id=speaker.profile_id,
            profile_name=profile_name,
            total_speech_sec=speaker.total_speech_sec,
            segments_count=speaker.segments_count,
            clip_path=speaker.clip_path,
            match_similarity=speaker.match_similarity,
        )

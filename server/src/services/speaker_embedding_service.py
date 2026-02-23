from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_settings
from ..models.session import Session
from ..models.session_speaker import SessionSpeaker
from ..models.speaker_profile import SpeakerProfile
from .storage_service import StorageService

logger = logging.getLogger("uvicorn")


class SpeakerEmbeddingService:
    """Diarization + speaker embedding enrichment with persistent profiles."""

    def __init__(self, storage: StorageService) -> None:
        self._storage = storage
        cfg = get_settings().speaker()
        self._enabled = cfg.enabled
        self._hf_token = cfg.hf_token
        self._diarization_model = cfg.diarization_model
        self._embedding_model = cfg.embedding_model
        self._device = cfg.device
        self._similarity_threshold = cfg.similarity_threshold
        self._min_segment_seconds = cfg.min_segment_seconds
        self._max_segment_seconds = cfg.max_segment_seconds
        self._clip_seconds = cfg.clip_seconds
        self._runtime: dict[str, Any] | None = None

    async def enrich_transcript_segments(
        self,
        db: AsyncSession,
        session_obj: Session,
        audio_path: Path,
        segments: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not self._enabled:
            return segments, []
        if not self._hf_token:
            logger.warning("Speaker processing enabled but SPEAKER_HF_TOKEN missing. Skipping speaker enrichment.")
            return segments, []

        runtime = self._load_runtime()
        if runtime is None:
            return segments, []

        torch = runtime["torch"]
        torchaudio = runtime["torchaudio"]
        waveform = self._load_waveform_16k_mono(audio_path, torchaudio, torch)
        if waveform is None:
            return segments, []

        diarization = runtime["pipeline"](str(audio_path))
        diar_segments = self._extract_diarization_segments(diarization)
        if not diar_segments:
            logger.warning("No diarization segments generated for session %s.", session_obj.id)
            return segments, []

        profiles = self._build_profiles(waveform, diar_segments, runtime)
        if not profiles:
            logger.warning("No speaker profiles generated for session %s.", session_obj.id)
            return segments, []

        await db.execute(delete(SessionSpeaker).where(SessionSpeaker.session_id == session_obj.id))
        mapping = await self._persist_session_speakers(db, session_obj, profiles, waveform, torchaudio)
        enriched_segments = self._attach_speakers_to_segments(segments, diar_segments, mapping)
        speakers_payload = [self._to_payload(item) for item in mapping.values()]
        return enriched_segments, speakers_payload

    def _load_runtime(self) -> dict[str, Any] | None:
        if self._runtime is not None:
            return self._runtime
        try:
            import torch
            import torchaudio
            from pyannote.audio import Pipeline
            from speechbrain.inference.speaker import SpeakerRecognition
        except Exception as exc:  # noqa: BLE001
            logger.warning("Speaker dependencies are unavailable: %s. Skipping speaker enrichment.", exc)
            return None

        if self._device == "cuda" and not torch.cuda.is_available():
            logger.warning("SPEAKER_DEVICE=cuda but CUDA is unavailable. Falling back to CPU.")
            self._device = "cpu"

        logger.info("Loading speaker models on device=%s", self._device)
        try:
            pipeline = self._load_diarization_pipeline(Pipeline, self._diarization_model, self._hf_token)
            if self._device == "cuda":
                pipeline.to(torch.device("cuda"))
            verification = SpeakerRecognition.from_hparams(
                source=self._embedding_model,
                run_opts={"device": self._device},
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to initialize speaker models: %s", exc)
            return None

        self._runtime = {
            "torch": torch,
            "torchaudio": torchaudio,
            "pipeline": pipeline,
            "verification": verification,
            "model_device": self._device,
        }
        return self._runtime

    def _load_diarization_pipeline(self, Pipeline, model_id: str, hf_token: str):
        try:
            return Pipeline.from_pretrained(model_id, token=hf_token)
        except TypeError:
            return Pipeline.from_pretrained(model_id, use_auth_token=hf_token)

    def _load_waveform_16k_mono(self, audio_path: Path, torchaudio, torch):
        try:
            waveform, sample_rate = torchaudio.load(str(audio_path))
        except Exception:
            return self._decode_with_ffmpeg(audio_path, torchaudio, torch)

        if waveform.dim() == 1:
            waveform = waveform.unsqueeze(0)
        if waveform.size(0) > 1:
            waveform = waveform.mean(dim=0, keepdim=True)
        if sample_rate != 16000:
            waveform = torchaudio.functional.resample(waveform, sample_rate, 16000)
        return waveform.to(torch.float32)

    def _decode_with_ffmpeg(self, audio_path: Path, torchaudio, torch):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
            tmp_wav = Path(temp_file.name)
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(audio_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            str(tmp_wav),
        ]
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            if proc.returncode != 0:
                stderr = proc.stderr.decode("utf-8", errors="ignore")
                logger.warning("ffmpeg decode failed for %s: %s", audio_path.name, stderr.strip())
                return None
            waveform, sample_rate = torchaudio.load(str(tmp_wav))
            if sample_rate != 16000:
                waveform = torchaudio.functional.resample(waveform, sample_rate, 16000)
            if waveform.dim() == 1:
                waveform = waveform.unsqueeze(0)
            if waveform.size(0) > 1:
                waveform = waveform.mean(dim=0, keepdim=True)
            return waveform.to(torch.float32)
        finally:
            tmp_wav.unlink(missing_ok=True)

    def _extract_diarization_segments(self, diarization) -> list[tuple[float, float, str]]:
        annotation = getattr(diarization, "speaker_diarization", diarization)
        items: list[tuple[float, float, str]] = []
        for turn, _, speaker in annotation.itertracks(yield_label=True):
            items.append((float(turn.start), float(turn.end), str(speaker)))
        return items

    def _build_profiles(self, waveform, diar_segments, runtime: dict[str, Any]) -> dict[str, dict[str, Any]]:
        torch = runtime["torch"]
        verification = runtime["verification"]
        model_device = runtime["model_device"]
        grouped: dict[str, list[tuple[float, float]]] = {}
        for start, end, speaker in diar_segments:
            duration = end - start
            if duration < self._min_segment_seconds:
                continue
            grouped.setdefault(speaker, []).append((start, end))

        profiles: dict[str, dict[str, Any]] = {}
        with torch.inference_mode():
            for speaker_label, speaker_segments in grouped.items():
                emb_sum = None
                total_weight = 0.0
                for start, end in speaker_segments:
                    seg_duration = min(end - start, self._max_segment_seconds)
                    if seg_duration <= 0:
                        continue
                    start_f = max(0, int(start * 16000))
                    end_f = min(waveform.size(1), start_f + int(seg_duration * 16000))
                    if end_f <= start_f:
                        continue
                    chunk = waveform[:, start_f:end_f]
                    if chunk.numel() == 0:
                        continue
                    chunk_for_model = chunk.to(model_device)
                    emb = verification.encode_batch(chunk_for_model).squeeze(0).squeeze(0)
                    emb = emb.reshape(-1).to(torch.float32)
                    emb_sum = emb * seg_duration if emb_sum is None else emb_sum + emb * seg_duration
                    total_weight += seg_duration
                if emb_sum is None or total_weight <= 0:
                    continue
                profiles[speaker_label] = {
                    "embedding": (emb_sum / total_weight).detach().cpu(),
                    "segments": speaker_segments,
                    "total_speech_sec": round(total_weight, 3),
                    "segments_count": len(speaker_segments),
                }
        return profiles

    async def _persist_session_speakers(
        self,
        db: AsyncSession,
        session_obj: Session,
        profiles: dict[str, dict[str, Any]],
        waveform_cpu,
        torchaudio,
    ) -> dict[str, SessionSpeaker]:
        existing_profiles = (
            (
                await db.execute(
                    select(SpeakerProfile).where(SpeakerProfile.user_id == session_obj.user_id)
                )
            )
            .scalars()
            .all()
        )
        result: dict[str, SessionSpeaker] = {}
        for label, data in profiles.items():
            embedding = data["embedding"]
            embedding_list = [float(x) for x in embedding.tolist()]
            matched_profile, matched_similarity = self._match_profile(embedding_list, existing_profiles)
            clip_rel_path = self._save_representative_clip(
                session_obj,
                label,
                data["segments"],
                waveform_cpu,
                torchaudio,
            )

            if matched_profile is None:
                matched_profile = SpeakerProfile(
                    user_id=session_obj.user_id,
                    name=None,
                    embedding_json=embedding_list,
                    sample_clip_path=clip_rel_path,
                )
                db.add(matched_profile)
                await db.flush()
                existing_profiles.append(matched_profile)

            session_speaker = SessionSpeaker(
                session_id=session_obj.id,
                profile_id=matched_profile.id,
                label=label,
                display_name=matched_profile.name,
                embedding_json=embedding_list,
                clip_path=clip_rel_path,
                total_speech_sec=data["total_speech_sec"],
                segments_count=data["segments_count"],
                match_similarity=matched_similarity,
            )
            db.add(session_speaker)
            await db.flush()
            result[label] = session_speaker
        return result

    def _match_profile(self, embedding: list[float], profiles: list[SpeakerProfile]) -> tuple[SpeakerProfile | None, float | None]:
        best_profile = None
        best_similarity = -1.0
        for profile in profiles:
            similarity = self._cosine_similarity(embedding, profile.embedding_json)
            if similarity > best_similarity:
                best_similarity = similarity
                best_profile = profile
        if best_profile is None or best_similarity < self._similarity_threshold:
            return None, None
        return best_profile, round(best_similarity, 4)

    def _cosine_similarity(self, a: list[float], b: list[float]) -> float:
        if not a or not b or len(a) != len(b):
            return -1.0
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(y * y for y in b) ** 0.5
        if norm_a == 0 or norm_b == 0:
            return -1.0
        return dot / (norm_a * norm_b)

    def _save_representative_clip(self, session_obj: Session, label: str, segments, waveform_cpu, torchaudio) -> str | None:
        if not segments:
            return None
        longest = max(segments, key=lambda item: item[1] - item[0])
        start, end = longest
        clip_duration = min(end - start, self._clip_seconds)
        if clip_duration <= 0:
            return None
        start_f = max(0, int(start * 16000))
        end_f = min(waveform_cpu.size(1), start_f + int(clip_duration * 16000))
        if end_f <= start_f:
            return None
        clip_waveform = waveform_cpu[:, start_f:end_f]
        clip_dir = self._storage.media_root / str(session_obj.user_id) / "speaker_clips" / str(session_obj.id)
        clip_dir.mkdir(parents=True, exist_ok=True)
        safe_label = re.sub(r"[^A-Za-z0-9._-]+", "_", label).strip("_") or "speaker"
        clip_path = clip_dir / f"{safe_label}.wav"
        try:
            torchaudio.save(str(clip_path), clip_waveform, 16000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to save representative speaker clip for session %s: %s", session_obj.id, exc)
            return None
        relative = clip_path.relative_to(self._storage.media_root)
        return "/".join(relative.parts)

    def _attach_speakers_to_segments(
        self,
        segments: list[dict[str, Any]],
        diar_segments: list[tuple[float, float, str]],
        mapping: dict[str, SessionSpeaker],
    ) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for segment in segments:
            seg = dict(segment)
            start = self._as_float(seg.get("start"))
            end = self._as_float(seg.get("end"))
            if start is None or end is None or end <= start:
                enriched.append(seg)
                continue
            best_label = self._best_overlap_label(start, end, diar_segments)
            if best_label is None:
                enriched.append(seg)
                continue
            speaker_obj = mapping.get(best_label)
            if speaker_obj is None:
                enriched.append(seg)
                continue
            seg["speaker"] = speaker_obj.display_name or best_label
            seg["speaker_label"] = best_label
            seg["session_speaker_id"] = speaker_obj.id
            seg["speaker_name"] = speaker_obj.display_name
            enriched.append(seg)
        return enriched

    def _best_overlap_label(
        self,
        start: float,
        end: float,
        diar_segments: list[tuple[float, float, str]],
    ) -> str | None:
        overlaps: dict[str, float] = {}
        for d_start, d_end, label in diar_segments:
            overlap_start = max(start, d_start)
            overlap_end = min(end, d_end)
            overlap = max(0.0, overlap_end - overlap_start)
            if overlap > 0:
                overlaps[label] = overlaps.get(label, 0.0) + overlap
        if not overlaps:
            return None
        return max(overlaps, key=overlaps.get)

    def _as_float(self, value) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _to_payload(self, model: SessionSpeaker) -> dict[str, Any]:
        return {
            "id": model.id,
            "label": model.label,
            "display_name": model.display_name,
            "profile_id": model.profile_id,
            "profile_name": model.display_name,
            "total_speech_sec": model.total_speech_sec,
            "segments_count": model.segments_count,
            "clip_path": model.clip_path,
            "match_similarity": model.match_similarity,
        }

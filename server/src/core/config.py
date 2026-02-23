from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class JwtSettings(BaseModel):
    secret_key: str
    access_expires_minutes: int = Field(default=525600, ge=1)  # 1 year (365 * 24 * 60)
    refresh_expires_days: int = Field(default=365, ge=1)  # 1 year
    algorithm: str = "HS256"


class GeminiSettings(BaseModel):
    project_id: str
    location: str = "us-central1"
    model: str = "gemini-2.5-pro"
    api_key: Optional[str] = None


class StorageSettings(BaseModel):
    provider: Literal["local"] = "local"
    media_root: Path = Path("./media")


class SpeakerSettings(BaseModel):
    enabled: bool = False
    hf_token: Optional[str] = None
    diarization_model: str = "pyannote/speaker-diarization-3.1"
    embedding_model: str = "speechbrain/spkrec-ecapa-voxceleb"
    device: str = "cuda"
    similarity_threshold: float = 0.72
    min_segment_seconds: float = 0.8
    max_segment_seconds: float = 20.0
    clip_seconds: float = 15.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env",),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(alias="DATABASE_URL")
    jwt_secret: str = Field(alias="JWT_SECRET")
    access_expires_min: int = Field(default=525600, alias="ACCESS_EXPIRES_MIN")  # 1 year
    refresh_expires_days: int = Field(default=365, alias="REFRESH_EXPIRES_DAYS")  # 1 year
    storage_provider: Literal["local"] = Field(default="local", alias="STORAGE_PROVIDER")
    media_root: Path = Field(default=Path("./media"), alias="MEDIA_ROOT")
    gemini_project: str = Field(alias="GEMINI_PROJECT")
    gemini_location: str = Field(default="us-central1", alias="GEMINI_LOCATION")
    gemini_model: str = Field(default="gemini-2.5-pro", alias="GEMINI_MODEL")
    gemini_api_key: Optional[str] = Field(default=None, alias="GEMINI_API_KEY")
    background_poll_interval: int = Field(default=5, alias="BACKGROUND_POLL_INTERVAL")
    background_worker_concurrency: int = Field(
        default=2,
        ge=1,
        alias="BACKGROUND_WORKER_CONCURRENCY",
    )
    speaker_processing_enabled: bool = Field(default=False, alias="SPEAKER_PROCESSING_ENABLED")
    speaker_hf_token: Optional[str] = Field(default=None, alias="SPEAKER_HF_TOKEN")
    speaker_diarization_model: str = Field(
        default="pyannote/speaker-diarization-3.1",
        alias="SPEAKER_DIARIZATION_MODEL",
    )
    speaker_embedding_model: str = Field(
        default="speechbrain/spkrec-ecapa-voxceleb",
        alias="SPEAKER_EMBEDDING_MODEL",
    )
    speaker_device: str = Field(default="cuda", alias="SPEAKER_DEVICE")
    speaker_similarity_threshold: float = Field(default=0.72, alias="SPEAKER_SIMILARITY_THRESHOLD")
    speaker_min_segment_seconds: float = Field(default=0.8, alias="SPEAKER_MIN_SEGMENT_SECONDS")
    speaker_max_segment_seconds: float = Field(default=20.0, alias="SPEAKER_MAX_SEGMENT_SECONDS")
    speaker_clip_seconds: float = Field(default=15.0, alias="SPEAKER_CLIP_SECONDS")

    def jwt(self) -> JwtSettings:
        return JwtSettings(
            secret_key=self.jwt_secret,
            access_expires_minutes=self.access_expires_min,
            refresh_expires_days=self.refresh_expires_days,
        )

    def gemini(self) -> GeminiSettings:
        return GeminiSettings(
            project_id=self.gemini_project,
            location=self.gemini_location,
            model=self.gemini_model,
            api_key=self.gemini_api_key,
        )

    def storage(self) -> StorageSettings:
        return StorageSettings(provider=self.storage_provider, media_root=self.media_root)

    def speaker(self) -> SpeakerSettings:
        return SpeakerSettings(
            enabled=self.speaker_processing_enabled,
            hf_token=self.speaker_hf_token,
            diarization_model=self.speaker_diarization_model,
            embedding_model=self.speaker_embedding_model,
            device=self.speaker_device,
            similarity_threshold=self.speaker_similarity_threshold,
            min_segment_seconds=self.speaker_min_segment_seconds,
            max_segment_seconds=self.speaker_max_segment_seconds,
            clip_seconds=self.speaker_clip_seconds,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

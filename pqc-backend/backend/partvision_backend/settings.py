"""Environment-backed settings for the PartVision HTTP backend."""
from functools import lru_cache
import os
from pathlib import Path
import sys
from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
# STEP/STP is rejected explicitly by the inspection API (STEP_NOT_SUPPORTED) until the parts library (Phase 1).
DEFAULT_DRAWING_EXTENSIONS = (".dxf", ".json")


def _default_data_dir():
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA")
        if root:
            return Path(root) / "PartVision" / "backend-data"
        return Path.home() / "AppData" / "Local" / "PartVision" / "backend-data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "PartVision" / "backend-data"
    root = os.environ.get("XDG_DATA_HOME")
    return Path(root) / "partvision" / "backend-data" if root else \
        Path.home() / ".local" / "share" / "partvision" / "backend-data"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PQC_",
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://pqc_app:replace-this-password@127.0.0.1:5432/partvision"
    )
    data_dir: Path = Field(default_factory=_default_data_dir)
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    max_image_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0, le=2_147_483_647)
    max_drawing_upload_bytes: int = Field(default=50 * 1024 * 1024, gt=0, le=2_147_483_647)
    max_multipart_overhead_bytes: int = Field(default=1024 * 1024, gt=0, le=2_147_483_647)
    max_image_pixels: int = Field(default=20_000_000, gt=0, le=100_000_000)
    max_report_response_bytes: int = Field(default=5 * 1024 * 1024, gt=0, le=100 * 1024 * 1024)
    max_measurement_response_bytes: int = Field(default=5 * 1024 * 1024, gt=0, le=100 * 1024 * 1024)
    max_measurement_response_records: int = Field(default=5000, gt=0, le=100_000)
    supported_image_extensions: Annotated[tuple[str, ...], NoDecode] = DEFAULT_IMAGE_EXTENSIONS
    supported_drawing_extensions: Annotated[tuple[str, ...], NoDecode] = DEFAULT_DRAWING_EXTENSIONS
    log_level: str = "INFO"
    max_concurrent_inspections: int = Field(default=2, ge=1, le=32)
    inspection_timeout_seconds: int = Field(default=900, ge=1, le=86400)
    max_artifact_bytes: int = Field(default=100 * 1024 * 1024, gt=0, le=2_147_483_647)
    stale_processing_age_seconds: int = Field(default=3600, ge=60, le=604800)
    # Lens calibration (calibrate_camera.py JSON) used by live capture sessions when none was made through the API
    # (POST /api/v1/capture/lens-calibration). Unset = no lens correction, assumed field of view.
    camera_intrinsics_path: Path | None = None

    @field_validator("data_dir", mode="before")
    @classmethod
    def data_dir_must_be_outside_repository(cls, value):
        if value is None or not str(value).strip():
            return _default_data_dir()
        resolved = Path(value).expanduser().resolve()
        try:
            resolved.relative_to(REPOSITORY_ROOT)
        except ValueError:
            return resolved
        raise ValueError("PQC_DATA_DIR must be outside the source repository.")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("supported_image_extensions", "supported_drawing_extensions", mode="before")
    @classmethod
    def parse_extensions(cls, value):
        if isinstance(value, str):
            value = value.split(",")
        if not isinstance(value, (list, tuple)):
            raise ValueError("supported extensions must be a comma-separated string or list")
        extensions = tuple(
            (extension.strip().lower() if extension.strip().startswith(".") else "." + extension.strip().lower())
            for extension in value
            if extension.strip()
        )
        if not extensions or len(set(extensions)) != len(extensions):
            raise ValueError("supported extensions must be non-empty and unique")
        if any(len(extension) < 2 or not extension[1:].isalnum() for extension in extensions):
            raise ValueError("supported extensions must contain only letters and numbers after the dot")
        return extensions

    @model_validator(mode="after")
    def validate_stale_processing_age(self):
        if self.stale_processing_age_seconds <= self.inspection_timeout_seconds:
            raise ValueError("stale processing age must exceed the inspection timeout")
        return self

@lru_cache
def get_settings():
    return Settings()

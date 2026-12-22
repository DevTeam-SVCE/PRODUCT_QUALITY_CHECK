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
PLACEHOLDER_PASSWORD = "replace-this-password"  # the example value of .env.example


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
    # Authentication (partvision_backend/auth.py). auth_required=False keeps every API route open (as before);
    # True requires "Authorization: Bearer <token>" from POST /api/v1/auth/login on all inspection, history,
    # capture and library routes. Health checks and /api/v1/auth/* stay open.
    auth_required: bool = False
    # Self-registration: the FIRST account can always be created (bootstrap); further accounts only when True.
    auth_allow_registration: bool = False
    auth_session_hours: int = Field(default=12, ge=1, le=24 * 30)
    auth_max_failed_logins: int = Field(default=5, ge=1, le=100)   # per account, within the window below
    auth_lockout_minutes: int = Field(default=15, ge=1, le=24 * 60)
    # Parts library: predefined DXF/JSON drawings (+ optional NAME.part.json sidecars with approved tolerances).
    # When an inspection is submitted without a drawing (profile auto), the photo is matched against these and the
    # identified drawing is used. Read-only; may live inside the repository. Unset/missing folder = no library.
    drawing_library_dir: Path | None = Field(default_factory=lambda: REPOSITORY_ROOT / "dxf_files")
    identification_timeout_seconds: int = Field(default=300, ge=1, le=86400)
    # Which product model (Square / Circular) and face each library drawing is (partvision/products.py).
    product_models_file: Path = Field(default_factory=lambda: REPOSITORY_ROOT / "product_models.json")
    # Parts added through the app (POST /api/v1/library/parts from a STEP model) are written here; matched like
    # drawing_library_dir. Unset = {data_dir}/parts_library.
    parts_library_dir: Path | None = None
    step_conversion_timeout_seconds: int = Field(default=600, ge=1, le=86400)
    max_step_upload_bytes: int = Field(default=100 * 1024 * 1024, gt=0, le=2_147_483_647)

    def configuration_problems(self) -> list[str]:
        """Configuration that will not work, in words an operator can act on ([] = fine). Never contains secrets."""
        problems = []
        url = self.database_url.get_secret_value()
        if not url.strip():
            problems.append("PQC_DATABASE_URL is empty: set it in pqc-backend/.env (see .env.example).")
        elif PLACEHOLDER_PASSWORD in url:
            problems.append("PQC_DATABASE_URL still has the example password: set the real PostgreSQL connection in "
                            "pqc-backend/.env (see .env.example).")
        elif not url.startswith(("postgresql://", "postgresql+psycopg://")):
            problems.append("PQC_DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://user:password@host:port/db).")
        if self.drawing_library_dir is not None and not Path(self.drawing_library_dir).is_dir():
            problems.append(f"PQC_DRAWING_LIBRARY_DIR {self.drawing_library_dir} is not a folder: photos submitted "
                            "without a drawing cannot be identified.")
        if not Path(self.product_models_file).is_file():
            problems.append(f"PQC_PRODUCT_MODELS_FILE {self.product_models_file} does not exist: identified drawings "
                            "are not mapped to their product model.")
        if not self.cors_origins:
            problems.append("PQC_CORS_ORIGINS is empty: a browser frontend on another origin cannot call the API.")
        return problems

    def user_parts_library(self) -> Path:
        return Path(self.parts_library_dir) if self.parts_library_dir else Path(self.data_dir) / "parts_library"

    def library_dirs(self) -> list[Path]:
        """Folders searched for library drawings: the shipped library, then parts added through the app."""
        return [d for d in (self.drawing_library_dir, self.user_parts_library()) if d is not None]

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

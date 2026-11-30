"""Persistent inspection history and result records."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


def utc_now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    inspections: Mapped[list["Inspection"]] = relationship(back_populates="user")


class Inspection(Base):
    __tablename__ = "inspections"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="ck_inspections_status",
        ),
        Index("ix_inspections_status_created_at", "status", "created_at"),
        Index("ix_inspections_result_status_created_at", "result_status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PROCESSING", server_default="PROCESSING")
    result_status: Mapped[str | None] = mapped_column(String(32))
    profile: Mapped[str | None] = mapped_column(String(32))
    options: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    summary: Mapped[dict | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User | None] = relationship(back_populates="inspections")
    files: Mapped[list["File"]] = relationship(back_populates="inspection", cascade="all, delete-orphan")
    feature_results: Mapped[list["InspectionFeatureResult"]] = relationship(
        back_populates="inspection", cascade="all, delete-orphan"
    )


class File(Base):
    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('SOURCE_IMAGE', 'SOURCE_DRAWING', 'ANNOTATED_IMAGE', "
            "'REPORT_JSON', 'MEASUREMENTS_CSV', 'DEBUG_IMAGE')",
            name="ck_files_kind",
        ),
        Index("ix_files_inspection_kind", "inspection_id", "kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    inspection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    media_type: Mapped[str | None] = mapped_column(String(127))
    extension: Mapped[str | None] = mapped_column(String(16))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, server_default=func.now())

    inspection: Mapped[Inspection] = relationship(back_populates="files")


class InspectionFeatureResult(Base):
    __tablename__ = "inspection_feature_results"
    __table_args__ = (
        Index("ix_feature_results_inspection_status", "inspection_id", "status"),
        Index("ix_feature_results_inspection_feature", "inspection_id", "feature_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    inspection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False
    )
    feature_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    nominal_size: Mapped[float | None] = mapped_column(Float)
    measured_size: Mapped[float | None] = mapped_column(Float)
    nominal_x: Mapped[float | None] = mapped_column(Float)
    nominal_y: Mapped[float | None] = mapped_column(Float)
    measured_x: Mapped[float | None] = mapped_column(Float)
    measured_y: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, server_default=func.now())

    inspection: Mapped[Inspection] = relationship(back_populates="feature_results")

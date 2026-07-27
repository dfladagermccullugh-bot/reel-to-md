from __future__ import annotations

import enum
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, create_engine, event, inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .settings import runtime_paths


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    DOWNLOADED = "downloaded"
    ANALYZING = "analyzing"
    RENDERING = "rendering"
    SUCCEEDED = "succeeded"
    NEEDS_AUTH = "needs_auth"
    RATE_LIMITED = "rate_limited"
    SOURCE_UNAVAILABLE = "source_unavailable"
    UNSUPPORTED_MEDIA = "unsupported_media"
    FAILED_INTERNAL = "failed_internal"
    RECOVERED = "recovered"


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str] = mapped_column(Text, index=True)
    shortcode: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[str] = mapped_column(String(96), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=JobStatus.QUEUED.value, index=True)
    media_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_of: Mapped[str | None] = mapped_column(String(36), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    attempts: Mapped[list["JobAttempt"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", lazy="selectin"
    )


class JobAttempt(Base):
    __tablename__ = "job_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    stage: Mapped[str] = mapped_column(String(32))
    tool: Mapped[str] = mapped_column(String(64))
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    outcome: Mapped[str] = mapped_column(String(32), default="started")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    job: Mapped[Job] = relationship(back_populates="attempts")


_engine = None
SessionLocal: sessionmaker[Session] | None = None
_migrated = False


def get_engine():
    global _engine, SessionLocal
    if _engine is None:
        paths = runtime_paths()
        paths.ensure()
        _engine = create_engine(f"sqlite:///{paths.database_path}", connect_args={"check_same_thread": False})

        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert SessionLocal is not None
    return SessionLocal


def init_db() -> None:
    global _migrated
    if not _migrated:
        from alembic import command
        from alembic.config import Config

        engine = get_engine()
        table_names = set(inspect(engine).get_table_names())
        config = Config()
        config.set_main_option(
            "script_location",
            str(Path(__file__).resolve().parent / "migrations"),
        )
        config.set_main_option("sqlalchemy.url", str(engine.url))
        if "jobs" in table_names and "alembic_version" not in table_names:
            command.stamp(config, "head")
        else:
            command.upgrade(config, "head")
        _migrated = True
    _import_legacy_manifest()


def _import_legacy_manifest(legacy_path: Path | None = None) -> int:
    from .settings import BASE_DIR
    from .urls import ReelURL, ReelURLValidationError, parse_reel_url

    if legacy_path is None:
        if os.getenv("REELMD_DATA_DIR") and os.getenv("REELMD_IMPORT_LEGACY") != "1":
            return 0
        legacy_path = BASE_DIR / "manifest.sqlite"
    if not legacy_path.exists():
        return 0
    factory = get_session_factory()
    with factory() as session:
        if session.scalar(select(Job.id).where(Job.legacy_id.is_not(None)).limit(1)):
            return 0
        legacy = sqlite3.connect(legacy_path)
        legacy.row_factory = sqlite3.Row
        try:
            rows = list(legacy.execute("SELECT * FROM reels ORDER BY id"))
        except sqlite3.Error:
            legacy.close()
            return 0
        imported = 0
        recovered_keys = {
            (row["source_id"] or "", row["source_url"] or "")
            for row in rows
            if row["status"] == "processed"
        }
        for row in rows:
            try:
                reel = parse_reel_url(row["source_url"] or row["original_file"] or "")
            except ReelURLValidationError:
                source_id = row["source_id"] or ""
                if not source_id.startswith("instagram-"):
                    continue
                shortcode = source_id.removeprefix("instagram-")
                reel = ReelURL(
                    original=row["source_url"] or f"legacy:{shortcode}",
                    canonical=f"https://www.instagram.com/reel/{shortcode}/",
                    shortcode=shortcode,
                )
            status = JobStatus.SUCCEEDED.value if row["status"] == "processed" else JobStatus.FAILED_INTERNAL.value
            code = None
            message = None
            error = (row["error"] or "").lower()
            if row["status"] != "processed":
                key = (row["source_id"] or "", row["source_url"] or "")
                if key in recovered_keys:
                    status, code, message = (
                        JobStatus.RECOVERED.value,
                        "LEGACY_RECOVERED",
                        "A later attempt processed this Reel successfully.",
                    )
                elif any(term in error for term in ("cookie", "login", "authentication", "empty media")):
                    status, code, message = (
                        JobStatus.NEEDS_AUTH.value,
                        "AUTH_REQUIRED",
                        "Historical attempt required valid Instagram authentication.",
                    )
                elif "did not create a supported video" in error:
                    status, code, message = (
                        JobStatus.UNSUPPORTED_MEDIA.value,
                        "UNSUPPORTED_MEDIA",
                        "Historical downloader attempt did not return a Reel video.",
                    )
                elif "valid json" in error:
                    status, code, message = (
                        JobStatus.FAILED_INTERNAL.value,
                        "PROVIDER_OUTPUT_INVALID",
                        "Historical provider response did not match the extraction schema.",
                    )
                else:
                    status, code, message = (
                        JobStatus.SOURCE_UNAVAILABLE.value,
                        "SOURCE_UNAVAILABLE",
                        "Historical attempt could not access this Reel.",
                    )
            session.add(
                Job(
                    url=reel.original,
                    canonical_url=reel.canonical,
                    shortcode=reel.shortcode,
                    source_id=reel.source_id,
                    provider="gemini",
                    status=status,
                    media_path=row["original_file"] if row["status"] == "processed" else None,
                    output_path=row["markdown_file"],
                    error_code=code,
                    error_message=message,
                    legacy_id=row["id"],
                )
            )
            imported += 1
        session.commit()
        legacy.close()
        return imported


def import_legacy_manifest(path: Path) -> int:
    init_db()
    return _import_legacy_manifest(path.expanduser().resolve())


def reset_engine_for_tests() -> None:
    global _engine, SessionLocal, _migrated
    if _engine is not None:
        _engine.dispose()
    _engine = None
    SessionLocal = None
    _migrated = False

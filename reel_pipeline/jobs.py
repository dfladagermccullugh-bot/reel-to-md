from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from .db import sha256_file
from .media import ffprobe_metadata, unique_path
from .models import Job, JobAttempt, JobStatus, get_session_factory, init_db, utcnow
from .providers import ProviderConfigurationError, ProviderOutputError, get_analyzer
from .render import output_path, render_markdown
from .schemas import Extraction
from .settings import load_settings, runtime_paths
from .urls import ReelURL, parse_reel_url


class PipelineError(RuntimeError):
    def __init__(self, code: str, status: JobStatus, message: str):
        super().__init__(message)
        self.code = code
        self.status = status


def create_job(url_text: str, provider: str | None = None, retry_of: str | None = None) -> tuple[Job, bool]:
    init_db()
    reel = parse_reel_url(url_text)
    settings = load_settings()
    provider = provider or settings.get("default_provider") or "gemini"
    with get_session_factory()() as session:
        existing = session.scalar(
            select(Job)
            .where(Job.shortcode == reel.shortcode, Job.status == JobStatus.SUCCEEDED.value)
            .order_by(Job.created_at.desc())
        )
        if existing and not retry_of:
            return existing, True
        reused_media = None
        if retry_of:
            parent = session.get(Job, retry_of)
            if parent and parent.media_path and Path(parent.media_path).exists():
                reused_media = parent.media_path
        job = Job(
            url=reel.original,
            canonical_url=reel.canonical,
            shortcode=reel.shortcode,
            source_id=reel.source_id,
            provider=provider,
            retry_of=retry_of,
            media_path=reused_media,
            status=JobStatus.DOWNLOADED.value if reused_media else JobStatus.QUEUED.value,
        )
        session.add(job)
        session.commit()
        _ = job.attempts
        return job, False


def serialize_job(job: Job, include_attempts: bool = True) -> dict[str, Any]:
    public_base = __import__("os").getenv("PUBLIC_BASE_URL", "").rstrip("/")
    status_path = f"/api/v1/jobs/{job.id}"
    output_available = bool(job.output_path and Path(job.output_path).is_file())
    value = {
        "id": job.id,
        "url": job.canonical_url,
        "shortcode": job.shortcode,
        "provider": job.provider,
        "model": job.model,
        "status": job.status,
        "output_path": job.output_path,
        "output_available": output_available,
        "output_url": f"/api/v1/jobs/{job.id}/markdown" if output_available else None,
        "status_url": f"{public_base}{status_path}" if public_base else status_path,
        "error_code": job.error_code,
        "error_message": job.error_message,
        "retry_of": job.retry_of,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }
    if include_attempts:
        value["attempts"] = [
            {
                "stage": attempt.stage,
                "tool": attempt.tool,
                "outcome": attempt.outcome,
                "error_code": attempt.error_code,
                "message": attempt.message,
            }
            for attempt in job.attempts
        ]
    return value


def list_jobs(limit: int = 20) -> list[Job]:
    init_db()
    with get_session_factory()() as session:
        return list(
            session.scalars(
                select(Job)
                .options(selectinload(Job.attempts))
                .order_by(Job.created_at.desc())
                .limit(min(max(limit, 1), 100))
            )
        )


def get_job(job_id: str) -> Job | None:
    init_db()
    with get_session_factory()() as session:
        return session.scalar(select(Job).options(selectinload(Job.attempts)).where(Job.id == job_id))


def claim_job(worker_id: str | None = None) -> str | None:
    init_db()
    worker_id = worker_id or socket.gethostname()
    now = utcnow()
    with get_session_factory()() as session:
        candidate = session.scalar(
            select(Job.id)
            .where(
                Job.status.in_(
                    [
                        JobStatus.QUEUED.value,
                        JobStatus.DOWNLOADING.value,
                        JobStatus.DOWNLOADED.value,
                        JobStatus.ANALYZING.value,
                        JobStatus.RENDERING.value,
                    ]
                ),
                (Job.lease_expires_at.is_(None))
                | (Job.lease_expires_at < now)
                | (Job.lease_owner == worker_id),
            )
            .order_by(Job.created_at)
            .limit(1)
        )
        if not candidate:
            return None
        result = session.execute(
            update(Job)
            .where(
                Job.id == candidate,
                (Job.lease_expires_at.is_(None))
                | (Job.lease_expires_at < now)
                | (Job.lease_owner == worker_id),
            )
            .values(lease_owner=worker_id, lease_expires_at=now + timedelta(minutes=20))
        )
        session.commit()
        return candidate if result.rowcount else None


def process_job(job_id: str) -> None:
    paths = runtime_paths()
    settings = load_settings(paths)
    prompt = Path(__file__).resolve().parent / "prompts" / "extract.md"
    with get_session_factory()() as session:
        job = session.get(Job, job_id)
        if not job:
            return
        try:
            if not job.media_path or not Path(job.media_path).exists():
                _set_status(session, job, JobStatus.DOWNLOADING)
                media = _download_with_attempts(session, job, paths)
                final_media = paths.media_dir / job.id / media.name
                final_media.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(media), final_media)
                job.media_path = str(final_media)
                job.media_hash = sha256_file(final_media)
                _set_status(session, job, JobStatus.DOWNLOADED)
                duplicate = session.scalar(
                    select(Job)
                    .where(
                        Job.id != job.id,
                        Job.media_hash == job.media_hash,
                        Job.status == JobStatus.SUCCEEDED.value,
                    )
                    .order_by(Job.created_at.desc())
                )
                if duplicate and duplicate.output_path and Path(duplicate.output_path).is_file():
                    job.output_path = duplicate.output_path
                    job.model = duplicate.model
                    _set_status(session, job, JobStatus.SUCCEEDED)
                    return

            video = Path(job.media_path)
            max_media_bytes = int(os.getenv("REELMD_MAX_MEDIA_MB", "500")) * 1024 * 1024
            if video.stat().st_size > max_media_bytes:
                raise PipelineError(
                    "MEDIA_INVALID",
                    JobStatus.UNSUPPORTED_MEDIA,
                    f"Video exceeds the configured {max_media_bytes // 1024 // 1024} MB limit.",
                )
            metadata = ffprobe_metadata(video)
            if metadata.get("ffprobe_error"):
                raise PipelineError("MEDIA_INVALID", JobStatus.UNSUPPORTED_MEDIA, "Downloaded file is not a valid video.")
            max_duration = float(os.getenv("REELMD_MAX_DURATION_SECONDS", "1800"))
            if float(metadata.get("duration_seconds") or 0) > max_duration:
                raise PipelineError(
                    "MEDIA_INVALID",
                    JobStatus.UNSUPPORTED_MEDIA,
                    f"Video exceeds the configured {int(max_duration)} second duration limit.",
                )
            _set_status(session, job, JobStatus.ANALYZING)
            analyzer = get_analyzer(job.provider, settings, prompt, paths.models_dir)
            extraction = _analyze_with_attempts(session, job, analyzer, video, metadata, paths)
            job.model = getattr(analyzer, "model", None) or getattr(analyzer, "analysis_model", None)
            _set_status(session, job, JobStatus.RENDERING)
            source = {"source_url": job.canonical_url, "source_id": job.source_id}
            output = output_path(paths.output_dir, extraction.model_dump(), source)
            prefix = "".join(
                character for character in str(settings.get("output_filename_prefix") or "") if character.isalnum() or character in "-_"
            ).strip("-_")
            if prefix:
                output = unique_path(output.with_name(f"{prefix}_{output.name}"))
            output.write_text(render_markdown(extraction.model_dump(), source), encoding="utf-8")
            job.output_path = str(output)
            job.error_code = None
            job.error_message = None
            _set_status(session, job, JobStatus.SUCCEEDED)
        except PipelineError as exc:
            job.status = exc.status.value
            job.error_code = exc.code
            job.error_message = str(exc)
            _release(session, job)
        except ProviderConfigurationError as exc:
            job.status = JobStatus.FAILED_INTERNAL.value
            job.error_code = "PROVIDER_AUTH"
            job.error_message = str(exc)
            _release(session, job)
        except Exception as exc:
            job.status = JobStatus.FAILED_INTERNAL.value
            job.error_code = "INTERNAL"
            job.error_message = _safe_message(exc)
            _release(session, job)


def _download_with_attempts(session: Session, job: Job, paths) -> Path:
    stage = paths.staging_dir / job.id
    stage.mkdir(parents=True, exist_ok=True)
    errors = []
    attempt_number = 0
    for tool in ("gallery-dl", "yt-dlp"):
        for retry_number in range(1, 4):
            attempt_number += 1
            attempt = _start_attempt(session, job, "download", tool, attempt_number)
            try:
                before = {p.resolve() for p in stage.rglob("*") if p.is_file()}
                if tool == "gallery-dl":
                    command = ["gallery-dl", "--no-part", "-D", str(stage)]
                else:
                    command = [
                        "yt-dlp",
                        "--no-playlist",
                        "--restrict-filenames",
                        "--merge-output-format",
                        "mp4",
                        "-o",
                        str(stage / "%(id)s.%(ext)s"),
                    ]
                cookie_path = paths.cookies_path
                if cookie_path.exists():
                    command.extend(["--cookies", str(cookie_path)])
                command.append(job.canonical_url)
                with tempfile.TemporaryFile() as log:
                    result = subprocess.run(
                        command,
                        check=False,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        timeout=int(os.getenv("REELMD_DOWNLOADER_TIMEOUT", "300")),
                    )
                    size = log.tell()
                    log.seek(max(0, size - 65536))
                    output = log.read(65536).decode("utf-8", errors="replace")
                candidates = [
                    p
                    for p in stage.rglob("*")
                    if p.is_file()
                    and p.resolve() not in before
                    and p.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm", ".mpeg", ".mpg"}
                ]
                if result.returncode == 0 and candidates:
                    selected = max(candidates, key=lambda p: p.stat().st_size)
                    _finish_attempt(session, attempt, "succeeded", message=selected.name)
                    return selected
                code, status, message = _classify_download_error(output, bool(cookie_path.exists()), bool(candidates))
                _finish_attempt(session, attempt, "failed", code, message)
                errors.append((code, status, message))
                if status == JobStatus.SOURCE_UNAVAILABLE:
                    raise PipelineError(code, status, message)
                if status in {JobStatus.NEEDS_AUTH, JobStatus.UNSUPPORTED_MEDIA}:
                    break
                if retry_number < 3:
                    time.sleep(retry_number * 2)
            except subprocess.TimeoutExpired:
                _finish_attempt(session, attempt, "failed", "DOWNLOAD_TRANSIENT", "Downloader timed out.")
                errors.append(("DOWNLOAD_TRANSIENT", JobStatus.RATE_LIMITED, "Downloader timed out."))
                if retry_number < 3:
                    time.sleep(retry_number * 2)
    code, status, message = errors[-1] if errors else (
        "UNSUPPORTED_MEDIA",
        JobStatus.UNSUPPORTED_MEDIA,
        "Instagram did not return a supported Reel video.",
    )
    raise PipelineError(code, status, message)


def _analyze_with_attempts(session: Session, job: Job, analyzer, video: Path, metadata: dict, paths) -> Extraction:
    source = {"source_url": job.canonical_url, "source_id": job.source_id}
    last_error = None
    for number in range(1, 4):
        attempt = _start_attempt(session, job, "analyze", job.provider, number)
        try:
            extraction = analyzer.analyze(video, source, metadata)
            _finish_attempt(session, attempt, "succeeded")
            return extraction
        except ProviderOutputError as exc:
            last_error = exc
            raw_path = paths.errors_dir / f"{job.id}-{job.provider}-{number}.txt"
            raw_path.write_text(exc.raw_text, encoding="utf-8")
            _finish_attempt(session, attempt, "failed", "PROVIDER_OUTPUT_INVALID", str(exc))
            break
        except Exception as exc:
            last_error = exc
            code = _provider_error_code(exc)
            _finish_attempt(session, attempt, "failed", code, _safe_message(exc))
            if code in {"PROVIDER_AUTH", "PROVIDER_OUTPUT_INVALID"}:
                break
            time.sleep(number * 2)
    code = _provider_error_code(last_error)
    raise PipelineError(code, JobStatus.FAILED_INTERNAL, _safe_message(last_error))


def _classify_download_error(output: str, has_cookies: bool, has_video: bool):
    lowered = output.lower()
    if any(term in lowered for term in ("login", "cookies", "authentication", "empty media response")):
        return (
            "AUTH_REQUIRED",
            JobStatus.NEEDS_AUTH,
            "Instagram authentication is required or the saved cookies are no longer valid.",
        )
    if any(term in lowered for term in ("not available", "private", "deleted", "404", "does not exist")):
        return ("SOURCE_UNAVAILABLE", JobStatus.SOURCE_UNAVAILABLE, "The Reel is private, deleted, or unavailable.")
    if any(term in lowered for term in ("429", "rate limit", "too many requests")):
        return ("RATE_LIMITED", JobStatus.RATE_LIMITED, "Instagram rate-limited the downloader; retry later.")
    if not has_video:
        return ("UNSUPPORTED_MEDIA", JobStatus.UNSUPPORTED_MEDIA, "The Instagram link did not contain a supported Reel video.")
    return ("DOWNLOAD_TRANSIENT", JobStatus.RATE_LIMITED, "The Reel download failed temporarily; retry later.")


def _provider_error_code(exc: Exception | None) -> str:
    text = str(exc or "").lower()
    if any(term in text for term in ("api key", "unauthorized", "authentication", "401")):
        return "PROVIDER_AUTH"
    if any(term in text for term in ("429", "rate limit", "quota")):
        return "PROVIDER_RATE_LIMIT"
    if isinstance(exc, ProviderOutputError):
        return "PROVIDER_OUTPUT_INVALID"
    return "PROVIDER_TRANSIENT"


def _safe_message(exc: Exception | None) -> str:
    text = str(exc or "Unknown error").replace("\n", " ").strip()
    return text[:1000]


def _set_status(session: Session, job: Job, status: JobStatus) -> None:
    job.status = status.value
    job.updated_at = utcnow()
    if status == JobStatus.SUCCEEDED:
        job.lease_owner = None
        job.lease_expires_at = None
    session.commit()


def _release(session: Session, job: Job) -> None:
    job.lease_owner = None
    job.lease_expires_at = None
    job.updated_at = utcnow()
    session.commit()


def _start_attempt(session: Session, job: Job, stage: str, tool: str, number: int) -> JobAttempt:
    attempt = JobAttempt(job_id=job.id, stage=stage, tool=tool, attempt_number=number)
    session.add(attempt)
    session.commit()
    return attempt


def _finish_attempt(
    session: Session,
    attempt: JobAttempt,
    outcome: str,
    error_code: str | None = None,
    message: str | None = None,
) -> None:
    attempt.outcome = outcome
    attempt.error_code = error_code
    attempt.message = message
    attempt.finished_at = utcnow()
    session.commit()

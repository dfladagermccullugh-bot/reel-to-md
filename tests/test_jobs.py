import subprocess

from reel_pipeline.jobs import claim_job, create_job, get_job, list_jobs, process_job, serialize_job
from reel_pipeline.models import JobStatus, get_session_factory
from reel_pipeline.schemas import Extraction


def test_create_and_retry_job_reuses_media(isolated_runtime):
    job, deduplicated = create_job("https://www.instagram.com/reel/Abc123/")
    assert not deduplicated
    assert job.status == JobStatus.QUEUED.value

    media = isolated_runtime / "reel.mp4"
    media.write_bytes(b"video")
    with get_session_factory()() as session:
        stored = session.get(type(job), job.id)
        stored.media_path = str(media)
        stored.status = JobStatus.FAILED_INTERNAL.value
        session.commit()

    retry, _ = create_job(job.canonical_url, "openai", retry_of=job.id)
    assert retry.status == JobStatus.DOWNLOADED.value
    assert retry.media_path == str(media)
    assert serialize_job(retry)["status_url"].endswith(retry.id)


def test_successful_job_is_deduplicated():
    job, _ = create_job("https://www.instagram.com/reel/Abc123/")
    with get_session_factory()() as session:
        stored = session.get(type(job), job.id)
        stored.status = JobStatus.SUCCEEDED.value
        session.commit()
    same, deduplicated = create_job("https://instagram.com/reels/Abc123/?igsh=x")
    assert deduplicated
    assert same.id == job.id
    assert len(list_jobs()) == 1
    assert get_job(job.id).shortcode == "Abc123"


def test_interrupted_job_can_be_reclaimed_by_same_worker():
    job, _ = create_job("https://www.instagram.com/reel/Abc123/")
    assert claim_job("worker-a") == job.id
    with get_session_factory()() as session:
        stored = session.get(type(job), job.id)
        stored.status = JobStatus.ANALYZING.value
        session.commit()
    assert claim_job("worker-b") is None
    assert claim_job("worker-a") == job.id


def test_process_downloaded_media_end_to_end(isolated_runtime, monkeypatch):
    media = isolated_runtime / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=320x240:d=1",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-shortest",
            str(media),
        ],
        check=True,
        capture_output=True,
    )
    job, _ = create_job("https://www.instagram.com/reel/Abc123/")
    with get_session_factory()() as session:
        stored = session.get(type(job), job.id)
        stored.media_path = str(media)
        stored.status = JobStatus.DOWNLOADED.value
        session.commit()

    class FakeAnalyzer:
        name = "gemini"
        model = "fake"

        def analyze(self, *_args, **_kwargs):
            return Extraction(title="Verified pipeline", full_transcript="Test transcript.")

    monkeypatch.setattr("reel_pipeline.jobs.get_analyzer", lambda *_args, **_kwargs: FakeAnalyzer())
    process_job(job.id)
    completed = get_job(job.id)
    assert completed.status == JobStatus.SUCCEEDED.value
    assert completed.output_path
    assert "Verified pipeline" in open(completed.output_path, encoding="utf-8").read()

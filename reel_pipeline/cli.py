from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from .config import Config, make_config
from .db import (
    connect,
    create_pending,
    find_by_hash,
    find_processed_by_source,
    record_url_failure,
    sha256_file,
    sha256_text,
    update_status,
)
from .gemini_client import GeminiJSONError, extract_video, parse_json_text
from .ingest import download_url, load_sidecar, scan_inbox
from .media import archive_if_from_inbox, ffprobe_metadata, prepare_video
from .render import output_path, render_markdown


Extractor = Callable[[Path, dict[str, Any], dict[str, Any], Config], dict[str, Any]]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 1 and _is_url(argv[0]):
        argv = ["process", "--url", argv[0]]

    parser = argparse.ArgumentParser(description="Turn short videos into structured Markdown knowledge notes.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    process_parser = subparsers.add_parser("process", help="Process videos from file, URL, or inbox scan.")
    source = process_parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--scan", action="store_true", help="Process every supported video in inbox/.")
    source.add_argument("--file", type=Path, help="Process one local video file.")
    source.add_argument("--url", help="Download one URL, then process it.")
    process_parser.add_argument(
        "--downloader",
        choices=("auto", "yt-dlp", "gallery-dl"),
        default=None,
        help="Downloader to use for --url. Defaults to DEFAULT_DOWNLOADER from .env.",
    )
    process_parser.add_argument("--cookies", type=Path, help="Netscape cookies.txt file for Instagram.")
    process_parser.add_argument("--cookies-from-browser", help="Browser name for downloader cookie extraction, e.g. chrome.")

    subparsers.add_parser("smoke", help="Run the minimal smoke check without Gemini or real media.")
    args = parser.parse_args(argv)

    if args.command == "smoke":
        return run_smoke()

    config = make_config()
    config.ensure_dirs()
    conn = connect(config.db_path)

    if args.url:
        source = source_from_url(args.url)
        existing = find_processed_by_source(conn, source.get("source_url"), source.get("source_id"))
        if existing:
            print(f"Skipped already processed URL: {existing['markdown_file']}")
            return 0

        try:
            video = download_url(
                args.url,
                config.inbox_dir,
                downloader=args.downloader or config.default_downloader,
                cookies=args.cookies or config.instagram_cookies,
                cookies_from_browser=args.cookies_from_browser or config.cookies_from_browser,
                gallery_dl_bin=config.gallery_dl_bin,
            )
        except Exception as exc:
            record_url_failure(conn, args.url, str(exc), source_id=source.get("source_id"))
            print(f"URL download failed. Drop the video into inbox manually. Error: {exc}")
            return 1
        return process_files([video], config, conn, source_override=source)

    if args.file:
        return process_files([args.file], config, conn)

    return process_files(scan_inbox(config.inbox_dir), config, conn)


def process_files(
    paths: list[Path],
    config: Config,
    conn: sqlite3.Connection,
    extractor: Extractor | None = None,
    source_override: dict[str, Any] | None = None,
) -> int:
    if not paths:
        print("No videos to process.")
        return 0

    failures = 0
    for path in paths:
        try:
            result = process_file(path, config, conn, extractor=extractor, source_override=source_override)
            print(result)
        except Exception as exc:
            failures += 1
            print(f"Failed: {path}: {exc}")
    return 1 if failures else 0


def process_file(
    path: Path,
    config: Config,
    conn: sqlite3.Connection,
    extractor: Extractor | None = None,
    source_override: dict[str, Any] | None = None,
) -> str:
    video_path = path.expanduser().resolve()
    if not video_path.exists():
        raise FileNotFoundError(video_path)

    source = {**(source_override or {}), **load_sidecar(video_path)}
    file_hash = sha256_file(video_path)
    existing = find_by_hash(conn, file_hash)
    if existing and existing["status"] == "processed":
        return f"Skipped duplicate: {video_path.name}"
    if existing:
        if existing["source_url"]:
            source.setdefault("source_url", existing["source_url"])
        if existing["source_id"]:
            source.setdefault("source_id", existing["source_id"])
        if existing["creator"]:
            source.setdefault("creator", existing["creator"])
    source.setdefault("source_id", f"file-{file_hash[:12]}")

    create_pending(
        conn,
        file_hash=file_hash,
        original_file=str(video_path),
        source_url=source.get("source_url"),
        creator=source.get("creator"),
        source_id=source.get("source_id"),
    )
    update_status(conn, file_hash, "processing")

    try:
        media_metadata = ffprobe_metadata(video_path)
        prepared = prepare_video(video_path, config.processing_dir)
        active_extractor = extractor or _gemini_extractor
        extraction = active_extractor(prepared, source, media_metadata, config)
        config.output_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = output_path(config.output_dir, extraction, source)
        markdown_path.write_text(render_markdown(extraction, source), encoding="utf-8")
        update_status(conn, file_hash, "processed", markdown_file=str(markdown_path), error=None)
        archive_if_from_inbox(video_path, config.inbox_dir, config.archive_dir)
        return f"Processed: {video_path.name} -> {markdown_path}"
    except Exception as exc:
        if isinstance(exc, GeminiJSONError):
            raw_path = _write_raw_gemini_error(config, file_hash, exc.raw_text)
            update_status(conn, file_hash, "failed", error=f"{exc} Raw response: {raw_path}")
            raise RuntimeError(f"{exc} Raw response saved to {raw_path}") from exc
        update_status(conn, file_hash, "failed", error=str(exc))
        raise


def run_smoke() -> int:
    with tempfile.TemporaryDirectory() as raw_dir:
        base = Path(raw_dir)
        prompt_dir = base / "prompts"
        prompt_dir.mkdir(parents=True)
        (prompt_dir / "extract.md").write_text("Return JSON.", encoding="utf-8")
        config = Config(
            base_dir=base,
            inbox_dir=base / "inbox",
            processing_dir=base / "processing",
            archive_dir=base / "archive",
            errors_dir=base / "errors",
            processed_dir=base / "processed",
            output_dir=base / "processed",
            db_path=base / "manifest.sqlite",
            prompt_path=prompt_dir / "extract.md",
            gemini_api_key="",
            gemini_model="gemini-3.5-flash",
            gallery_dl_bin="gallery-dl",
            default_downloader="auto",
            instagram_cookies=None,
            cookies_from_browser=None,
        )
        config.ensure_dirs()
        video = config.inbox_dir / "sample.mp4"
        video.write_bytes(b"not a real mp4; smoke only")
        video.with_suffix(".json").write_text(
            '{"source_url":"https://www.instagram.com/reel/example","creator":"@sample","tags":["copywriting"]}',
            encoding="utf-8",
        )

        conn = connect(config.db_path)
        scanned = scan_inbox(config.inbox_dir)
        assert scanned == [video]
        assert load_sidecar(video)["creator"] == "@sample"
        process_file(video, config, conn, extractor=_fake_extractor)
        assert len(list(config.processed_dir.glob("*.md"))) == 1

        duplicate = config.inbox_dir / "duplicate.mp4"
        duplicate.write_bytes(b"not a real mp4; smoke only")
        duplicate_result = process_file(duplicate, config, conn, extractor=_fake_extractor)
        assert "Skipped duplicate" in duplicate_result
        assert parse_json_text('{"title":"ok"}\n}')["title"] == "ok"
        assert parse_json_text('{"title":"ok"')["title"] == "ok"
        assert parse_json_text('{"notes_for_claude":"ok."\nclients."\n}')["notes_for_claude"] == "ok."
        assert parse_json_text('{"notes_for_claude":"ok."\n posts."\n}\n}')["notes_for_claude"] == "ok."
        assert parse_json_text('{"notes_for_claude":"ok."\n."\n  "\n}')["notes_for_claude"] == "ok."

        record_url_failure(conn, "https://www.instagram.com/reel/fail", "download failed")
        failed = conn.execute("SELECT status FROM reels WHERE original_file LIKE ?", ("%/fail",)).fetchone()
        assert failed and failed["status"] == "failed"
        conn.close()
        shutil.rmtree(config.archive_dir, ignore_errors=True)
    print("Smoke check passed.")
    return 0


def _gemini_extractor(video_path: Path, source: dict[str, Any], media_metadata: dict[str, Any], config: Config) -> dict[str, Any]:
    return extract_video(
        video_path=video_path,
        source=source,
        media_metadata=media_metadata,
        api_key=config.gemini_api_key,
        model=config.gemini_model,
        prompt_path=config.prompt_path,
    )


def source_from_url(url: str) -> dict[str, str]:
    match = re.search(r"instagram\.com/(?:[^/?#]+/)?(?:p|tv|reels?)/(?:[^/?#]+/)?(?P<id>[^/?#&]+)", url)
    if match:
        return {"source_url": url, "source_id": f"instagram-{match.group('id')}"}
    return {"source_url": url, "source_id": f"url-{sha256_text(url)[:12]}"}


def _is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def _write_raw_gemini_error(config: Config, file_hash: str, raw_text: str) -> Path:
    config.errors_dir.mkdir(parents=True, exist_ok=True)
    path = config.errors_dir / f"gemini-raw-{file_hash[:12]}.txt"
    path.write_text(raw_text, encoding="utf-8")
    return path


def _fake_extractor(
    video_path: Path,
    source: dict[str, Any],
    media_metadata: dict[str, Any],
    config: Config,
) -> dict[str, Any]:
    return {
        "title": "Sample Reel Note",
        "one_sentence_summary": "A smoke-test note was rendered from mocked extraction data.",
        "core_idea": "The pipeline can render structured Markdown without a real API call.",
        "tags": ["copywriting"],
        "key_takeaways": ["Sidecar metadata is loaded.", "Markdown output is generated."],
        "action_items": ["Drop real videos into inbox.", "Run the process command."],
        "recommended_resources": [],
        "frameworks_or_mental_models": [],
        "content_ideas": ["Turn a short tip into a writing prompt."],
        "notable_phrases": [],
        "open_questions_or_claims_to_verify": [],
        "full_transcript": "Mock transcript.",
        "notes_for_claude": "Use this note as structured project context.",
    }

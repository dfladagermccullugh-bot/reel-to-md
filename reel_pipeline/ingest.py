from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


SUPPORTED_VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".m4v",
    ".mpeg",
    ".mpg",
    ".avi",
    ".flv",
    ".webm",
    ".wmv",
    ".3gp",
    ".3gpp",
}


def scan_inbox(inbox_dir: Path) -> list[Path]:
    if not inbox_dir.exists():
        return []
    return sorted(
        path
        for path in inbox_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS
    )


def load_sidecar(video_path: Path) -> dict[str, Any]:
    sidecar = video_path.with_suffix(".json")
    if not sidecar.exists():
        return {}
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid sidecar JSON at {sidecar}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Sidecar JSON must be an object: {sidecar}")
    return data


def download_url(
    url: str,
    inbox_dir: Path,
    downloader: str = "auto",
    cookies: Path | None = None,
    cookies_from_browser: str | None = None,
    gallery_dl_bin: str = "gallery-dl",
) -> Path:
    if downloader not in {"auto", "yt-dlp", "gallery-dl"}:
        raise ValueError("downloader must be auto, yt-dlp, or gallery-dl")

    errors = []
    if downloader in {"auto", "yt-dlp"}:
        try:
            return download_with_ytdlp(url, inbox_dir, cookies, cookies_from_browser)
        except Exception as exc:
            if downloader == "yt-dlp":
                raise
            errors.append(f"yt-dlp: {exc}")

    if downloader in {"auto", "gallery-dl"}:
        try:
            return download_with_gallery_dl(url, inbox_dir, cookies, cookies_from_browser, gallery_dl_bin)
        except Exception as exc:
            errors.append(f"gallery-dl: {exc}")

    raise RuntimeError("; ".join(errors) or "No downloader was attempted.")


def download_with_ytdlp(
    url: str,
    inbox_dir: Path,
    cookies: Path | None = None,
    cookies_from_browser: str | None = None,
) -> Path:
    inbox_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(inbox_dir / "%(id)s.%(ext)s")
    command = [
        "yt-dlp",
        "--no-playlist",
        "--extractor-args",
        "instagram:app_id=ios",
        "-f",
        "bv*+ba/b",
        "--merge-output-format",
        "mp4",
        "--restrict-filenames",
        "--print",
        "after_move:filepath",
        "-o",
        output_template,
    ]
    _add_cookie_args(command, cookies, cookies_from_browser)
    command.append(url)
    try:
        result = subprocess.run(command, check=False, text=True, capture_output=True)
    except FileNotFoundError as exc:
        raise RuntimeError("yt-dlp is not installed or not on PATH.") from exc

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "yt-dlp failed without output."
        raise RuntimeError(message)

    candidates = [
        Path(line.strip())
        for line in result.stdout.splitlines()
        if line.strip() and Path(line.strip()).suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS
    ]
    if not candidates:
        raise RuntimeError("yt-dlp completed but did not report a downloaded video path.")
    return candidates[-1]


def download_with_gallery_dl(
    url: str,
    inbox_dir: Path,
    cookies: Path | None = None,
    cookies_from_browser: str | None = None,
    gallery_dl_bin: str = "gallery-dl",
) -> Path:
    inbox_dir.mkdir(parents=True, exist_ok=True)
    before = {path.resolve() for path in scan_inbox(inbox_dir)}
    command = [
        gallery_dl_bin,
        "--no-part",
        "-D",
        str(inbox_dir),
    ]
    _add_cookie_args(command, cookies, cookies_from_browser)
    command.append(url)
    try:
        result = subprocess.run(command, check=False, text=True, capture_output=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"{gallery_dl_bin} is not installed or not executable.") from exc

    after = {path.resolve() for path in scan_inbox(inbox_dir)}
    new_files = sorted(after - before, key=lambda p: p.stat().st_size if p.exists() else 0, reverse=True)
    if new_files:
        return new_files[0]

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "gallery-dl failed without output."
        raise RuntimeError(message)
    raise RuntimeError("gallery-dl completed but did not create a supported video file.")


def _add_cookie_args(command: list[str], cookies: Path | None, cookies_from_browser: str | None) -> None:
    if cookies:
        command.extend(["--cookies", str(cookies)])
    if cookies_from_browser:
        command.extend(["--cookies-from-browser", cookies_from_browser])

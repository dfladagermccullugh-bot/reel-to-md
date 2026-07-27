from __future__ import annotations

import json
import mimetypes
import shutil
import subprocess
from pathlib import Path
from typing import Any


GEMINI_SUPPORTED_EXTENSIONS = {
    ".mp4",
    ".mpeg",
    ".mpg",
    ".mov",
    ".avi",
    ".flv",
    ".webm",
    ".wmv",
    ".3gp",
    ".3gpp",
}


def mime_type_for(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed:
        return guessed
    if path.suffix.lower() == ".mov":
        return "video/mov"
    return "video/mp4"


def ffprobe_metadata(path: Path) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        result = subprocess.run(command, check=False, text=True, capture_output=True)
    except FileNotFoundError:
        return {"ffprobe_available": False}
    if result.returncode != 0:
        return {"ffprobe_available": True, "ffprobe_error": result.stderr.strip()}

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"ffprobe_available": True, "ffprobe_error": "ffprobe returned invalid JSON"}

    video_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = data.get("format", {})
    return {
        "ffprobe_available": True,
        "duration_seconds": _float_or_none(fmt.get("duration")),
        "format_name": fmt.get("format_name"),
        "video_codec": video_stream.get("codec_name"),
        "audio_codec": audio_stream.get("codec_name"),
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
    }


def prepare_video(path: Path, processing_dir: Path) -> Path:
    if path.suffix.lower() in GEMINI_SUPPORTED_EXTENSIONS:
        return path
    processing_dir.mkdir(parents=True, exist_ok=True)
    output_path = processing_dir / f"{path.stem}.mp4"
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(path),
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    try:
        result = subprocess.run(command, check=False, text=True, capture_output=True)
    except FileNotFoundError as exc:
        raise RuntimeError("ffmpeg is required to normalize unsupported video formats.") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg failed to normalize video.")
    return output_path


def archive_if_from_inbox(path: Path, inbox_dir: Path, archive_dir: Path) -> Path | None:
    try:
        path.resolve().relative_to(inbox_dir.resolve())
    except ValueError:
        return None

    archive_dir.mkdir(parents=True, exist_ok=True)
    target = unique_path(archive_dir / path.name)
    shutil.move(str(path), str(target))

    sidecar = path.with_suffix(".json")
    if sidecar.exists():
        shutil.move(str(sidecar), str(unique_path(archive_dir / sidecar.name)))
    return target


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

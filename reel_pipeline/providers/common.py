from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from typing import Any

from ..schemas import Extraction


def build_prompt(prompt_path: Path, source: dict[str, Any], metadata: dict[str, Any], transcript: str = "") -> str:
    prompt = prompt_path.read_text(encoding="utf-8")
    context = {"source": source, "media_metadata": metadata}
    if transcript:
        context["transcript"] = transcript
    return prompt + "\n\nKnown metadata:\n" + json.dumps(context, indent=2, ensure_ascii=False)


def extract_audio(video_path: Path, work_dir: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    output = work_dir / "audio.mp3"
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(output)],
        check=False,
        text=True,
        capture_output=True,
        timeout=300,
    )
    if result.returncode != 0 or not output.exists():
        raise RuntimeError(result.stderr[-2000:] or "ffmpeg could not extract audio.")
    return output


def sample_frames(video_path: Path, work_dir: Path, duration: float | None, maximum: int = 12) -> list[Path]:
    work_dir.mkdir(parents=True, exist_ok=True)
    duration = max(float(duration or 30), 1)
    count = min(maximum, max(3, int(duration // 5) + 1))
    interval = max(duration / count, 1)
    pattern = work_dir / "frame-%03d.jpg"
    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{interval:.3f},scale='min(1280,iw)':-2",
            "-frames:v",
            str(maximum),
            str(pattern),
        ],
        check=False,
        text=True,
        capture_output=True,
        timeout=300,
    )
    frames = sorted(work_dir.glob("frame-*.jpg"))
    if result.returncode != 0 or not frames:
        raise RuntimeError(result.stderr[-2000:] or "ffmpeg could not sample video frames.")
    return frames


def data_url(path: Path) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def validate_extraction(value: Any) -> Extraction:
    if isinstance(value, Extraction):
        return value
    if hasattr(value, "model_dump"):
        value = value.model_dump()
    if isinstance(value, str):
        value = json.loads(value)
    return Extraction.model_validate(value)

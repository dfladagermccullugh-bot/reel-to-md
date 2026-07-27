from __future__ import annotations

import base64
import tempfile
from pathlib import Path
from typing import Any

import requests

from ..schemas import Extraction
from .base import ProviderConfigurationError, ProviderOutputError
from .common import build_prompt, extract_audio, sample_frames, validate_extraction


class OllamaAnalyzer:
    name = "ollama"

    def __init__(self, settings: dict[str, Any], prompt_path: Path, models_dir: Path):
        self.url = (settings.get("ollama_url") or "http://ollama:11434").rstrip("/")
        self.model = settings.get("ollama_model") or "gemma3:4b"
        self.whisper_model = settings.get("whisper_model") or "small"
        self.prompt_path = prompt_path
        self.models_dir = models_dir

    def validate_config(self) -> None:
        try:
            response = requests.get(f"{self.url}/api/tags", timeout=5)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ProviderConfigurationError(f"Cannot connect to Ollama at {self.url}.") from exc

    def analyze(self, video_path: Path, source: dict[str, Any], metadata: dict[str, Any]) -> Extraction:
        self.validate_config()
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ProviderConfigurationError("Install the 'ollama' extra to enable local transcription.") from exc

        with tempfile.TemporaryDirectory(prefix="reelmd-ollama-") as raw:
            work = Path(raw)
            audio = extract_audio(video_path, work)
            whisper = WhisperModel(
                self.whisper_model,
                device="cpu",
                compute_type="int8",
                download_root=str(self.models_dir),
            )
            segments, _info = whisper.transcribe(str(audio))
            transcript = " ".join(segment.text.strip() for segment in segments)
            frames = sample_frames(video_path, work, metadata.get("duration_seconds"))
            prompt = build_prompt(self.prompt_path, source, metadata, transcript)
            raw_text = ""
            for repair in (False, True):
                content = prompt
                if repair:
                    content += "\n\nRepair the prior invalid result. Return a complete object matching the schema exactly."
                payload = {
                    "model": self.model,
                    "stream": False,
                    "format": Extraction.model_json_schema(),
                    "messages": [
                        {
                            "role": "user",
                            "content": content,
                            "images": [base64.b64encode(frame.read_bytes()).decode("ascii") for frame in frames],
                        }
                    ],
                }
                response = requests.post(f"{self.url}/api/chat", json=payload, timeout=900)
                if response.status_code >= 400:
                    raise RuntimeError(f"Ollama request failed ({response.status_code}).")
                raw_text = response.json().get("message", {}).get("content", "")
                try:
                    return validate_extraction(raw_text)
                except Exception:
                    continue
            raise ProviderOutputError("Ollama returned invalid structured output.", raw_text)

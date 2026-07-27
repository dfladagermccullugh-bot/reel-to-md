from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from openai import OpenAI

from ..schemas import Extraction
from .base import ProviderConfigurationError, ProviderOutputError
from .common import build_prompt, data_url, extract_audio, sample_frames, validate_extraction


class OpenAIAnalyzer:
    name = "openai"

    def __init__(self, settings: dict[str, Any], prompt_path: Path):
        self.api_key = settings.get("openai_api_key") or ""
        self.transcription_model = settings.get("openai_transcription_model") or "gpt-4o-mini-transcribe"
        self.analysis_model = settings.get("openai_analysis_model") or "gpt-4o-mini"
        self.prompt_path = prompt_path

    def validate_config(self) -> None:
        if not self.api_key:
            raise ProviderConfigurationError("Configure an OpenAI API key in Settings.")

    def analyze(self, video_path: Path, source: dict[str, Any], metadata: dict[str, Any]) -> Extraction:
        self.validate_config()
        client = OpenAI(api_key=self.api_key)
        with tempfile.TemporaryDirectory(prefix="reelmd-openai-") as raw:
            work = Path(raw)
            audio = extract_audio(video_path, work)
            with audio.open("rb") as handle:
                transcription = client.audio.transcriptions.create(model=self.transcription_model, file=handle)
            transcript = getattr(transcription, "text", None) or str(transcription)
            frames = sample_frames(video_path, work, metadata.get("duration_seconds"))
            content: list[dict[str, Any]] = [
                {"type": "input_text", "text": build_prompt(self.prompt_path, source, metadata, transcript)}
            ]
            content.extend({"type": "input_image", "image_url": data_url(frame)} for frame in frames)
            raw = ""
            last_error: Exception | None = None
            for repair in (False, True):
                request_content = list(content)
                if repair:
                    request_content[0] = {
                        "type": "input_text",
                        "text": request_content[0]["text"]
                        + "\n\nRepair the prior invalid result. Return a complete object matching the schema exactly.",
                    }
                response = client.responses.parse(
                    model=self.analysis_model,
                    input=[{"role": "user", "content": request_content}],
                    text_format=Extraction,
                )
                raw = getattr(response, "output_text", "") or ""
                try:
                    return validate_extraction(response.output_parsed)
                except Exception as exc:
                    last_error = exc
            raise ProviderOutputError(f"OpenAI returned invalid structured output: {last_error}", raw)

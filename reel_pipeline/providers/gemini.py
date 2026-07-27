from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from google import genai

from ..schemas import Extraction
from .base import ProviderConfigurationError, ProviderOutputError
from .common import build_prompt, validate_extraction


class GeminiAnalyzer:
    name = "gemini"

    def __init__(self, settings: dict[str, Any], prompt_path: Path):
        self.api_key = settings.get("gemini_api_key") or ""
        self.model = settings.get("gemini_model") or "gemini-3.6-flash"
        self.prompt_path = prompt_path

    def validate_config(self) -> None:
        if not self.api_key:
            raise ProviderConfigurationError("Configure a Gemini API key in Settings.")

    def analyze(self, video_path: Path, source: dict[str, Any], metadata: dict[str, Any]) -> Extraction:
        self.validate_config()
        client = genai.Client(api_key=self.api_key)
        uploaded = client.files.upload(file=str(video_path))
        deadline = time.time() + 300
        while time.time() < deadline:
            state = str(getattr(getattr(uploaded, "state", None), "name", "")).upper()
            if not state or state == "ACTIVE":
                break
            if state == "FAILED":
                raise RuntimeError("Gemini rejected the uploaded video.")
            time.sleep(3)
            uploaded = client.files.get(name=uploaded.name)
        else:
            raise TimeoutError("Gemini video processing timed out.")

        prompt = build_prompt(self.prompt_path, source, metadata)
        raw = ""
        for repair in (False, True):
            repair_prompt = prompt if not repair else prompt + "\n\nReturn a complete object matching the required schema exactly."
            response = client.models.generate_content(
                model=self.model,
                contents=[uploaded, repair_prompt],
                config={
                    "response_mime_type": "application/json",
                    "response_schema": Extraction,
                },
            )
            raw = getattr(response, "text", "") or ""
            try:
                parsed = getattr(response, "parsed", None)
                return validate_extraction(parsed if parsed is not None else raw)
            except Exception:
                continue
        raise ProviderOutputError("Gemini returned invalid structured output.", raw)

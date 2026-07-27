from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from ..schemas import Extraction


class ProviderConfigurationError(RuntimeError):
    pass


class ProviderOutputError(RuntimeError):
    def __init__(self, message: str, raw_text: str = ""):
        super().__init__(message)
        self.raw_text = raw_text


class Analyzer(Protocol):
    name: str

    def validate_config(self) -> None: ...

    def analyze(self, video_path: Path, source: dict[str, Any], metadata: dict[str, Any]) -> Extraction: ...


def get_analyzer(name: str, settings: dict[str, Any], prompt_path: Path, models_dir: Path) -> Analyzer:
    if name == "gemini":
        from .gemini import GeminiAnalyzer

        return GeminiAnalyzer(settings, prompt_path)
    if name == "openai":
        from .openai_provider import OpenAIAnalyzer

        return OpenAIAnalyzer(settings, prompt_path)
    if name == "ollama":
        from .ollama import OllamaAnalyzer

        return OllamaAnalyzer(settings, prompt_path, models_dir)
    raise ProviderConfigurationError(f"Unknown provider: {name}")

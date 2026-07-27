from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Resource(BaseModel):
    type: Literal["book", "youtube_video", "tool", "person", "article", "other"] = "other"
    title: str
    creator_or_author: str = ""
    context: str = ""


class Extraction(BaseModel):
    title: str = "Inferred Title"
    one_sentence_summary: str = ""
    core_idea: str = ""
    tags: list[str] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    recommended_resources: list[Resource] = Field(default_factory=list)
    frameworks_or_mental_models: list[str] = Field(default_factory=list)
    content_ideas: list[str] = Field(default_factory=list)
    notable_phrases: list[str] = Field(default_factory=list)
    open_questions_or_claims_to_verify: list[str] = Field(default_factory=list)
    full_transcript: str = ""
    notes_for_claude: str = ""


ProviderName = Literal["gemini", "openai", "ollama"]


class JobCreate(BaseModel):
    url: str
    provider: ProviderName | None = None


class RetryRequest(BaseModel):
    provider: ProviderName | None = None


class SetupPayload(BaseModel):
    default_provider: ProviderName = "gemini"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.6-flash"
    openai_api_key: str | None = None
    openai_transcription_model: str = "gpt-4o-mini-transcribe"
    openai_analysis_model: str = "gpt-4o-mini"
    ollama_url: str = "http://ollama:11434"
    ollama_model: str = "gemma3:4b"
    whisper_model: str = "small"
    output_filename_prefix: str = ""

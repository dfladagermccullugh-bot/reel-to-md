from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .media import unique_path


def render_markdown(extraction: dict[str, Any], source: dict[str, Any], processed_at: datetime | None = None) -> str:
    processed_at = processed_at or datetime.now(timezone.utc)
    title = _text(extraction.get("title"), "Inferred Title")
    tags = _list_text(source.get("tags")) or _list_text(extraction.get("tags"))
    lines = [
        f"# {title}",
        "",
        f"Source ID: {_text(source.get('source_id'), 'Not provided')}",
        f"Source URL: {_text(source.get('source_url'), 'Not provided')}",
        f"Processed: {processed_at.isoformat(timespec='seconds')}",
        f"Tags: {', '.join(tags) if tags else 'None'}",
        "",
        "## One-Sentence Summary",
        _text(extraction.get("one_sentence_summary")),
        "",
        "## Core Idea",
        _text(extraction.get("core_idea")),
        "",
        "## Key Takeaways",
        _bullets(extraction.get("key_takeaways")),
        "",
        "## Action Items",
        _bullets(extraction.get("action_items")),
        "",
        "## Recommended Resources",
        _resources(extraction.get("recommended_resources")),
        "",
        "## Frameworks or Mental Models",
        _bullets(extraction.get("frameworks_or_mental_models")),
        "",
        "## Content Ideas Inspired by This",
        _bullets(extraction.get("content_ideas")),
        "",
        "## Notable Phrases",
        _bullets(extraction.get("notable_phrases")),
        "",
        "## Open Questions or Claims to Verify",
        _bullets(extraction.get("open_questions_or_claims_to_verify")),
        "",
        "## Full Transcript",
        _text(extraction.get("full_transcript")),
        "",
        "## Notes for a Later AI Assistant",
        _text(extraction.get("notes_for_claude")),
        "",
    ]
    return "\n".join(lines)


def output_path(output_dir: Path, extraction: dict[str, Any], source: dict[str, Any]) -> Path:
    date = datetime.now(timezone.utc).date().isoformat()
    source_id = _slug(source.get("source_id") or "source")
    title = _slug(extraction.get("title") or "reel-note")
    return unique_path(output_dir / f"{date}_{source_id}_{title}.md")


def _resources(value: Any) -> str:
    if not value:
        return "- None identified."
    if not isinstance(value, list):
        return f"- {_text(value)}"
    lines = []
    for item in value:
        if isinstance(item, dict):
            title = _text(item.get("title"), "Untitled")
            resource_type = _text(item.get("type"), "resource")
            author = _text(item.get("creator_or_author"), "")
            context = _text(item.get("context"), "")
            label = f"{title} ({resource_type})"
            if author:
                label += f" - {author}"
            if context:
                label += f": {context}"
            lines.append(f"- {label}")
        else:
            lines.append(f"- {_text(item)}")
    return "\n".join(lines) if lines else "- None identified."


def _bullets(value: Any) -> str:
    items = _list_text(value)
    if not items:
        return "- None identified."
    return "\n".join(f"- {item}" for item in items)


def _list_text(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [_text(item) for item in value if _text(item)]
    text = _text(value)
    return [text] if text else []


def _text(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    if isinstance(value, str):
        return value.strip() or fallback
    return str(value).strip() or fallback


def _slug(value: Any) -> str:
    text = _text(value, "item").lower()
    text = text.replace("@", "")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:80] or "item"

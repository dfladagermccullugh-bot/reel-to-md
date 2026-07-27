from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any


_JSON_KEY_LINE = re.compile(r'^\s*"([^"\\]|\\.)+"\s*:')
_JSON_STRING_ITEM_LINE = re.compile(r'^\s*"([^"\\]|\\.)*"\s*,?\s*$')


class GeminiJSONError(RuntimeError):
    def __init__(self, message: str, raw_text: str):
        super().__init__(message)
        self.raw_text = raw_text


def extract_video(
    video_path: Path,
    source: dict[str, Any],
    media_metadata: dict[str, Any],
    api_key: str,
    model: str,
    prompt_path: Path,
) -> dict[str, Any]:
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required for real video processing.")

    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError("Install google-genai in the active Python environment.") from exc

    prompt = build_prompt(prompt_path, source, media_metadata)
    client = genai.Client(api_key=api_key)
    uploaded = client.files.upload(file=str(video_path))
    uploaded = wait_for_active_file(client, uploaded)
    return parse_json_text(_run_model(client, model, uploaded, prompt, video_path))


def _run_model(client: Any, model: str, uploaded: Any, prompt: str, video_path: Path) -> str:
    config = {"response_mime_type": "application/json"}
    try:
        response = client.models.generate_content(model=model, contents=[uploaded, prompt], config=config)
    except TypeError:
        response = client.models.generate_content(model=model, contents=[uploaded, prompt])
    return _response_text(response)


def _response_text(response: Any) -> str:
    text = getattr(response, "output_text", None) or getattr(response, "text", None)
    if text:
        return str(text)
    if isinstance(response, dict):
        return str(response.get("output_text") or response.get("text") or "")
    return str(response)


def build_prompt(prompt_path: Path, source: dict[str, Any], media_metadata: dict[str, Any]) -> str:
    prompt = prompt_path.read_text(encoding="utf-8")
    context = {
        "source": source,
        "media_metadata": media_metadata,
    }
    return prompt + "\n\nKnown metadata:\n" + json.dumps(context, indent=2, ensure_ascii=True)


def wait_for_active_file(client: Any, file_obj: Any, timeout_seconds: int = 300) -> Any:
    deadline = time.time() + timeout_seconds
    current = file_obj
    while time.time() < deadline:
        state = _state_name(getattr(current, "state", None))
        if not state or state == "ACTIVE":
            return current
        if state == "FAILED":
            raise RuntimeError("Gemini file processing failed.")
        time.sleep(5)
        current = client.files.get(name=current.name)
    raise RuntimeError("Gemini file processing timed out.")


def parse_json_text(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        parsed = _parse_first_json_object(cleaned) or _parse_without_stray_lines(cleaned)
        if parsed is None:
            raise GeminiJSONError("Gemini did not return valid JSON.", text) from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini JSON response must be an object.")
    return parsed


def _parse_first_json_object(text: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    start = text.find("{")
    if start < 0:
        return None
    try:
        parsed, _ = decoder.raw_decode(text[start:])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _parse_without_stray_lines(text: str) -> dict[str, Any] | None:
    lines = []
    for line in text.splitlines():
        stripped = line.lstrip()
        if not stripped:
            continue
        if (
            stripped.startswith(("{", "}", "[", "]"))
            or _JSON_KEY_LINE.match(line)
            or _JSON_STRING_ITEM_LINE.match(line)
        ):
            lines.append(line)
    cleaned = "\n".join(lines).strip()
    for candidate in _repair_json_candidates(cleaned):
        parsed = _load_json_object(candidate)
        if parsed is not None:
            return parsed
    return None


def _load_json_object(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return _parse_first_json_object(text)
    return parsed if isinstance(parsed, dict) else None


def _repair_json_candidates(text: str) -> list[str]:
    candidates = [text]
    missing_closing_braces = _brace_delta(text)
    if missing_closing_braces > 0:
        candidates.append(text + ("\n}" * missing_closing_braces))
    return candidates


def _brace_delta(text: str) -> int:
    delta = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            delta += 1
        elif char == "}":
            delta -= 1
    return delta


def _state_name(state: Any) -> str | None:
    if state is None:
        return None
    name = getattr(state, "name", None)
    if name:
        return str(name).upper()
    return str(state).upper()

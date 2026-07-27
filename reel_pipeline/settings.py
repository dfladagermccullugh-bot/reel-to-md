from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .schemas import SetupPayload


BASE_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class RuntimePaths:
    data_dir: Path
    output_dir: Path
    database_path: Path
    media_dir: Path
    staging_dir: Path
    errors_dir: Path
    secrets_dir: Path
    models_dir: Path
    settings_path: Path
    cookies_path: Path

    def ensure(self) -> None:
        for path in (
            self.data_dir,
            self.output_dir,
            self.media_dir,
            self.staging_dir,
            self.errors_dir,
            self.secrets_dir,
            self.models_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def runtime_paths() -> RuntimePaths:
    data = Path(os.getenv("REELMD_DATA_DIR", str(BASE_DIR / ".reelmd"))).expanduser().resolve()
    output = Path(os.getenv("REELMD_OUTPUT_DIR", str(BASE_DIR / "processed"))).expanduser().resolve()
    return RuntimePaths(
        data_dir=data,
        output_dir=output,
        database_path=data / "reelmd.sqlite",
        media_dir=data / "media",
        staging_dir=data / "staging",
        errors_dir=data / "errors",
        secrets_dir=data / "secrets",
        models_dir=data / "models",
        settings_path=data / "secrets" / "settings.json",
        cookies_path=data / "secrets" / "instagram_cookies.txt",
    )


DEFAULT_SETTINGS = SetupPayload().model_dump()


def load_settings(paths: RuntimePaths | None = None) -> dict[str, Any]:
    paths = paths or runtime_paths()
    settings = dict(DEFAULT_SETTINGS)
    if paths.settings_path.exists():
        settings.update(json.loads(paths.settings_path.read_text(encoding="utf-8")))
    settings["setup_complete"] = paths.settings_path.exists()
    settings["cookies_configured"] = paths.cookies_path.exists()
    return settings


def save_settings(payload: SetupPayload, paths: RuntimePaths | None = None) -> None:
    paths = paths or runtime_paths()
    paths.ensure()
    current = load_settings(paths)
    values = payload.model_dump()
    for secret in ("gemini_api_key", "openai_api_key"):
        if not values.get(secret):
            values[secret] = current.get(secret)
    _atomic_secret_write(paths.settings_path, json.dumps(values, indent=2))


def masked_settings(paths: RuntimePaths | None = None) -> dict[str, Any]:
    values = load_settings(paths)
    for key in ("gemini_api_key", "openai_api_key"):
        values[key] = bool(values.get(key))
    return values


def validate_cookie_text(text: str) -> list[str]:
    if len(text.encode("utf-8")) > 5 * 1024 * 1024:
        raise ValueError("Cookie file exceeds the 5 MB limit.")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0] not in {"# Netscape HTTP Cookie File", "# HTTP Cookie File"}:
        raise ValueError("Cookies must use Netscape cookies.txt format.")
    cookie_lines = [line for line in lines if not line.startswith("#")]
    if not any("instagram.com" in line.lower() for line in cookie_lines):
        raise ValueError("Cookie file does not contain Instagram cookies.")
    warnings = []
    session_cookies = [line for line in cookie_lines if "\tsessionid\t" in line.lower()]
    if not session_cookies:
        warnings.append("No Instagram sessionid cookie was found; private Reels may fail.")
    else:
        unexpired = False
        for line in session_cookies:
            fields = line.split("\t")
            if len(fields) >= 7:
                try:
                    expires = int(fields[4])
                    unexpired = unexpired or expires == 0 or expires > int(time.time())
                except ValueError:
                    unexpired = True
        if not unexpired:
            warnings.append("The Instagram sessionid cookie appears to be expired.")
    return warnings


def save_cookies(text: str, paths: RuntimePaths | None = None) -> list[str]:
    paths = paths or runtime_paths()
    warnings = validate_cookie_text(text)
    paths.ensure()
    _atomic_secret_write(paths.cookies_path, text.replace("\r\n", "\n"))
    return warnings


def _atomic_secret_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temp = Path(handle.name)
    os.chmod(temp, 0o600)
    temp.replace(path)

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(path)
        return
    except ImportError:
        pass

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Config:
    base_dir: Path
    inbox_dir: Path
    processing_dir: Path
    archive_dir: Path
    errors_dir: Path
    processed_dir: Path
    output_dir: Path
    db_path: Path
    prompt_path: Path
    gemini_api_key: str
    gemini_model: str
    gallery_dl_bin: str
    default_downloader: str
    instagram_cookies: Path | None
    cookies_from_browser: str | None

    def ensure_dirs(self) -> None:
        for path in (
            self.inbox_dir,
            self.processing_dir,
            self.archive_dir,
            self.errors_dir,
            self.processed_dir,
            self.output_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def make_config(base_dir: Path = BASE_DIR) -> Config:
    load_env_file(base_dir / ".env")
    output_dir = Path(os.getenv("OUTPUT_DIR", str(base_dir / "processed"))).expanduser()
    return Config(
        base_dir=base_dir,
        inbox_dir=Path(os.getenv("INBOX_DIR", str(base_dir / "inbox"))).expanduser(),
        processing_dir=Path(os.getenv("PROCESSING_DIR", str(base_dir / "processing"))).expanduser(),
        archive_dir=Path(os.getenv("ARCHIVE_DIR", str(base_dir / "archive"))).expanduser(),
        errors_dir=Path(os.getenv("ERRORS_DIR", str(base_dir / "errors"))).expanduser(),
        processed_dir=Path(os.getenv("PROCESSED_DIR", str(base_dir / "processed"))).expanduser(),
        output_dir=output_dir,
        db_path=Path(os.getenv("DB_PATH", str(base_dir / "manifest.sqlite"))).expanduser(),
        prompt_path=Path(os.getenv("PROMPT_PATH", str(base_dir / "prompts" / "extract.md"))).expanduser(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
        gallery_dl_bin=os.getenv("GALLERY_DL_BIN", "gallery-dl"),
        default_downloader=os.getenv("DEFAULT_DOWNLOADER", "auto"),
        instagram_cookies=_optional_path(os.getenv("INSTAGRAM_COOKIES")),
        cookies_from_browser=os.getenv("COOKIES_FROM_BROWSER") or None,
    )


def _optional_path(value: str | None) -> Path | None:
    if not value:
        return None
    return Path(value).expanduser()

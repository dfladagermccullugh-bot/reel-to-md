from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit


_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")


class ReelURLValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ReelURL:
    original: str
    canonical: str
    shortcode: str

    @property
    def source_id(self) -> str:
        return f"instagram-{self.shortcode}"


def parse_reel_url(value: str) -> ReelURL:
    candidates = []
    for raw in _URL_RE.findall(value.strip()):
        candidate = raw.rstrip(".,;:!?)]]}")
        try:
            parsed = urlsplit(candidate)
        except ValueError:
            continue
        host = (parsed.hostname or "").lower().rstrip(".")
        if host not in {"instagram.com", "www.instagram.com"}:
            continue
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) == 2 and parts[0].lower() in {"reel", "reels", "p"} and _SHORTCODE_RE.fullmatch(parts[1]):
            path_kind = "p" if parts[0].lower() == "p" else "reel"
            candidates.append((candidate, parts[1], path_kind))

    unique = {shortcode: (original, path_kind) for original, shortcode, path_kind in candidates}
    if not unique:
        raise ReelURLValidationError("Enter a valid Instagram Reel URL.")
    if len(unique) != 1:
        raise ReelURLValidationError("Submit exactly one Instagram Reel URL.")
    shortcode, (original, path_kind) = next(iter(unique.items()))
    return ReelURL(
        original=original,
        canonical=f"https://www.instagram.com/{path_kind}/{shortcode}/",
        shortcode=shortcode,
    )

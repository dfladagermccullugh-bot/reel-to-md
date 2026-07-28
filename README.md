# Reel to MD

Reel to MD is a self-hosted, single-user tool that turns an Instagram Reel into a structured Markdown knowledge note. It runs on a trusted home LAN, provides a small web interface, and supports Gemini, OpenAI, and local Ollama analysis.

> Reel to MD has no built-in authentication. Put authentication and TLS in front of it before exposing it outside a trusted network.

## Quick start

Requirements: Docker Engine with Docker Compose.

```bash
git clone https://github.com/dfladagermccullugh-bot/reel-to-md.git
cd reel-to-md
cp .env.example .env
docker compose up --build -d
```

Open `http://SERVER-IP:8080/setup`, configure a provider, and upload a Netscape-format Instagram `cookies.txt`. Then return to the home page and paste an Instagram Reel URL.

Generated notes are written to `./output`. Application state, retained media, models, and secrets live in `./data`. Back up both directories.

To use the bundled Ollama service:

```bash
docker compose --profile ollama up --build -d
docker compose exec ollama ollama pull gemma3:4b
```

Local transcription downloads the configured faster-whisper model on first use.

## Supported input

The web API accepts one `instagram.com/reel/{shortcode}`, `instagram.com/reels/{shortcode}`, or `instagram.com/p/{shortcode}` permalink. Instagram sometimes shares Reels using the older `/p/` form, so those links are accepted as candidate Reels. Tracking parameters and share-sheet text are normalized. If a `/p/` link contains only images, it receives the actionable `unsupported_media` status. Profiles, stories, and non-Instagram URLs are rejected.

The legacy/manual file workflow remains available:

```bash
reelmd process-file ./inbox/reel.mp4
```

## CLI

```bash
reelmd submit "https://www.instagram.com/reel/SHORTCODE/"
reelmd jobs
reelmd retry JOB_ID --provider openai
reelmd config status
reelmd config import-cookies ./cookies.txt
```

Inside Compose, prefix commands with `docker compose exec web`.

To import an existing legacy `manifest.sqlite` into a Compose installation:

```bash
docker compose run --rm -v "$PWD/manifest.sqlite:/legacy.sqlite:ro" web \
  reelmd config migrate-legacy /legacy.sqlite
```

## Mobile sharing

On Android, install the site as a PWA. “Reel to MD” then appears as a share target for URLs and shared text.

On iPhone or iPad, create a Shortcut that accepts shared URLs and sends a JSON `POST` request containing `{"url": "Shortcut Input"}` to `http://SERVER-IP:8080/api/v1/jobs`. Detailed steps and the exact endpoint appear on the Settings page.

## Reverse proxies

Examples are provided in [`deploy/Caddyfile`](deploy/Caddyfile) and [`deploy/nginx.conf`](deploy/nginx.conf). Set `PUBLIC_BASE_URL` to the externally visible URL. For subpath hosting, also set `ROOT_PATH`.

Authentication is deliberately delegated to Caddy, nginx, Authelia, Authentik, Tailscale, or another upstream access-control service.

## Providers

- **Gemini** uploads the complete Reel and uses native audio/visual understanding.
- **OpenAI** transcribes extracted audio and analyzes the transcript with sampled frames.
- **Ollama** uses faster-whisper locally and sends transcript plus frames to a vision-capable model.

Provider fallback is manual so a retry cannot create unexpected cost or privacy changes.

More detailed guides are in [`docs/`](docs/).

## Failure behavior

Reel to MD distinguishes authentication requirements, unavailable/private sources, Instagram rate limits, unsupported media, invalid video, provider authentication, provider rate limits, and invalid structured output. Downloaded media is retained when analysis fails so another provider can be tried without downloading again.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
pytest
reelmd serve
```

The old `python -m reel_pipeline smoke` and `process` commands remain supported.

## Security and privacy

- Anyone who can reach the app can submit jobs and replace configuration.
- API keys and Instagram cookies are stored under `data/secrets` and are never returned by the API.
- Do not commit or share `data`, `output`, `.env`, cookies, databases, downloaded media, or raw provider responses.
- Browser-cookie extraction can expose cookies for unrelated sites. Prefer an Instagram-only Netscape cookie export.

## License

MIT

# Architecture

Reel to MD is a single-user queue built around FastAPI, SQLAlchemy, Alembic, SQLite in WAL mode, and one worker.

The `web` container validates Reel URLs, stores queued jobs, serves setup and status pages, and exposes the versioned API. The `worker` container leases one job at a time from the same SQLite database. Both use the same image and bind-mounted `/data` and `/output` directories.

Each job has separate downloader and provider attempts. A download runs in an isolated staging directory, tries gallery-dl and then yt-dlp with the same cookie file, validates video with ffprobe, hashes retained media, and only then invokes the selected provider. A provider retry creates a new job that reuses retained media.

SQLite, one worker, and a trusted LAN are deliberate v1 boundaries. Multi-user tenancy, Redis, distributed workers, and built-in authentication are outside scope.

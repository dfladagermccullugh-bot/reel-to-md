# Operations

## Backup and restore

Stop the stack, then back up `data/` and `output/` together. Restore both directories at the same paths before restarting. The database, retained media, models, errors, configuration, and secrets are under `data/`; generated Markdown is under `output/`.

## Troubleshooting

- `needs_auth`: replace Instagram cookies from setup or the CLI.
- `rate_limited`: wait, then retry; retained media is reused when available.
- `source_unavailable`: confirm the Reel still exists and the account/cookies can access it.
- `unsupported_media`: the link did not yield a valid Reel video.
- `PROVIDER_AUTH`: replace the selected provider key.
- `PROVIDER_RATE_LIMIT`: wait or explicitly retry with another provider.
- `PROVIDER_OUTPUT_INVALID`: inspect safe diagnostics, then retry; raw invalid output remains in `data/errors` and must not be shared publicly.

Use `docker compose ps`, `docker compose logs web worker`, `/health/live`, and `/health/ready` for diagnosis. Readiness remains unavailable until setup is saved and storage/database checks pass.

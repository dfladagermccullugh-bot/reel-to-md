from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import cli as legacy_cli
from .jobs import create_job, get_job, list_jobs, serialize_job
from .models import import_legacy_manifest
from .schemas import SetupPayload
from .settings import load_settings, masked_settings, runtime_paths, save_cookies, save_settings
from .worker import run_worker


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and (argv[0] in {"process", "smoke"} or argv[0].startswith(("http://", "https://"))):
        return legacy_cli.main(argv)

    parser = argparse.ArgumentParser(prog="reelmd", description="Self-hosted Instagram Reel to Markdown pipeline.")
    sub = parser.add_subparsers(dest="command", required=True)

    submit = sub.add_parser("submit")
    submit.add_argument("url")
    submit.add_argument("--provider", choices=("gemini", "openai", "ollama"))

    jobs_parser = sub.add_parser("jobs")
    jobs_parser.add_argument("--limit", type=int, default=20)

    retry = sub.add_parser("retry")
    retry.add_argument("job_id")
    retry.add_argument("--provider", choices=("gemini", "openai", "ollama"))

    process_file = sub.add_parser("process-file")
    process_file.add_argument("video", type=Path)

    worker = sub.add_parser("worker")
    worker.add_argument("--once", action="store_true")

    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)

    config = sub.add_parser("config")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("status")
    import_cookies = config_sub.add_parser("import-cookies")
    import_cookies.add_argument("path", nargs="?", type=Path)
    import_cookies.add_argument("--stdin", action="store_true")
    extract = config_sub.add_parser("extract-cookies")
    extract.add_argument("--browser", required=True)
    extract.add_argument("--profile")
    migrate = config_sub.add_parser("migrate-legacy")
    migrate.add_argument("path", type=Path)

    args = parser.parse_args(argv)
    if args.command == "submit":
        job, deduplicated = create_job(args.url, args.provider)
        print(json.dumps({**serialize_job(job, False), "deduplicated": deduplicated}, indent=2))
        return 0
    if args.command == "jobs":
        print(json.dumps([serialize_job(job, False) for job in list_jobs(args.limit)], indent=2))
        return 0
    if args.command == "retry":
        parent = get_job(args.job_id)
        if not parent:
            parser.error("Job not found.")
        job, _ = create_job(parent.canonical_url, args.provider or parent.provider, retry_of=parent.id)
        print(json.dumps(serialize_job(job, False), indent=2))
        return 0
    if args.command == "process-file":
        return legacy_cli.main(["process", "--file", str(args.video)])
    if args.command == "worker":
        run_worker(once=args.once)
        return 0
    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "reel_pipeline.web:app",
            host=args.host,
            port=args.port,
            proxy_headers=True,
            forwarded_allow_ips=os.getenv("TRUSTED_PROXY_IPS", "127.0.0.1"),
        )
        return 0
    if args.command == "config":
        if args.config_command == "status":
            print(json.dumps(masked_settings(), indent=2))
            return 0
        if args.config_command == "import-cookies":
            if args.stdin:
                text = sys.stdin.read()
            elif args.path:
                text = args.path.read_text(encoding="utf-8-sig")
            else:
                parser.error("Provide a path or --stdin.")
            warnings = save_cookies(text)
            print("Instagram cookies imported.")
            for warning in warnings:
                print(f"Warning: {warning}")
            return 0
        if args.config_command == "extract-cookies":
            destination = runtime_paths().cookies_path
            command = ["yt-dlp", "--cookies-from-browser", args.browser, "--cookies", str(destination)]
            if args.profile:
                command[2] = f"{args.browser}:{args.profile}"
            result = subprocess.run(command + ["https://www.instagram.com/"], check=False)
            return result.returncode
        if args.config_command == "migrate-legacy":
            imported = import_legacy_manifest(args.path)
            print(f"Imported {imported} legacy URL records.")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

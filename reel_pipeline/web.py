from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import requests
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .jobs import create_job, get_job, list_jobs, serialize_job
from .models import JobStatus, init_db
from .schemas import JobCreate, RetryRequest, SetupPayload
from .settings import (
    load_settings,
    masked_settings,
    runtime_paths,
    save_cookies,
    save_settings,
)
from .urls import ReelURLValidationError, parse_reel_url


PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_PATH = os.getenv("ROOT_PATH", "").rstrip("/")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    runtime_paths().ensure()
    init_db()
    yield


app = FastAPI(
    title="Reel to MD",
    version="0.1.0",
    root_path=ROOT_PATH,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
)
app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    settings = masked_settings()
    jobs = [serialize_job(job, include_attempts=False) for job in list_jobs(20)]
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"settings": settings, "jobs": jobs, "root_path": ROOT_PATH},
    )


@app.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={"settings": masked_settings(), "message": None, "warnings": []},
    )


@app.post("/setup", response_class=HTMLResponse)
async def save_setup(
    request: Request,
    default_provider: Annotated[str, Form()] = "gemini",
    gemini_api_key: Annotated[str | None, Form()] = None,
    gemini_model: Annotated[str, Form()] = "gemini-3.6-flash",
    openai_api_key: Annotated[str | None, Form()] = None,
    openai_transcription_model: Annotated[str, Form()] = "gpt-4o-mini-transcribe",
    openai_analysis_model: Annotated[str, Form()] = "gpt-4o-mini",
    ollama_url: Annotated[str, Form()] = "http://ollama:11434",
    ollama_model: Annotated[str, Form()] = "gemma3:4b",
    whisper_model: Annotated[str, Form()] = "small",
    output_filename_prefix: Annotated[str, Form()] = "",
    cookies: UploadFile | None = File(default=None),
):
    payload = SetupPayload(
        default_provider=default_provider,
        gemini_api_key=gemini_api_key or None,
        gemini_model=gemini_model,
        openai_api_key=openai_api_key or None,
        openai_transcription_model=openai_transcription_model,
        openai_analysis_model=openai_analysis_model,
        ollama_url=ollama_url,
        ollama_model=ollama_model,
        whisper_model=whisper_model,
        output_filename_prefix=output_filename_prefix,
    )
    warnings = []
    try:
        save_settings(payload)
        if cookies and cookies.filename:
            warnings = save_cookies((await cookies.read()).decode("utf-8-sig"))
        message = "Settings saved."
    except (ValueError, UnicodeDecodeError) as exc:
        message = f"Settings saved, but cookies were rejected: {exc}"
    return templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={"settings": masked_settings(), "message": message, "warnings": warnings},
    )


@app.post("/api/v1/setup")
def api_setup(payload: SetupPayload):
    save_settings(payload)
    return masked_settings()


@app.get("/api/v1/setup")
def api_setup_status():
    return masked_settings()


@app.post("/api/v1/setup/cookies")
async def api_upload_cookies(cookies: UploadFile = File(...)):
    try:
        warnings = save_cookies((await cookies.read()).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"configured": True, "warnings": warnings}


@app.get("/api/v1/setup/ollama")
def api_test_ollama():
    settings = load_settings()
    try:
        response = requests.get(f"{settings['ollama_url'].rstrip('/')}/api/tags", timeout=5)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail="Cannot connect to Ollama.") from exc
    return {"connected": True, "models": [model.get("name") for model in response.json().get("models", [])]}


@app.post("/api/v1/jobs", status_code=202)
def api_create_job(payload: JobCreate):
    try:
        job, deduplicated = create_job(payload.url, payload.provider)
    except ReelURLValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = serialize_job(job)
    result["deduplicated"] = deduplicated
    return result


@app.get("/api/v1/jobs")
def api_list_jobs(limit: int = 20):
    return [serialize_job(job, include_attempts=False) for job in list_jobs(limit)]


@app.get("/api/v1/jobs/{job_id}")
def api_get_job(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return serialize_job(job)


@app.post("/api/v1/jobs/{job_id}/retry", status_code=202)
def api_retry_job(job_id: str, payload: RetryRequest):
    parent = get_job(job_id)
    if not parent:
        raise HTTPException(status_code=404, detail="Job not found.")
    job, _ = create_job(parent.canonical_url, payload.provider or parent.provider, retry_of=parent.id)
    return serialize_job(job)


@app.get("/api/v1/jobs/{job_id}/markdown")
def api_job_markdown(job_id: str, download: bool = False):
    job = get_job(job_id)
    if not job or job.status != JobStatus.SUCCEEDED.value or not job.output_path:
        raise HTTPException(status_code=404, detail="Markdown output is not available.")
    path = Path(job.output_path)
    if not path.exists():
        raise HTTPException(status_code=410, detail="Markdown output no longer exists.")
    return FileResponse(
        path,
        media_type="text/markdown; charset=utf-8",
        filename=path.name if download else None,
        content_disposition_type="attachment" if download else "inline",
    )


@app.post("/share")
async def share_target(
    request: Request,
    title: Annotated[str, Form()] = "",
    text: Annotated[str, Form()] = "",
    url: Annotated[str, Form()] = "",
):
    combined = "\n".join(part for part in (url, text, title) if part)
    try:
        reel = parse_reel_url(combined)
        job, _ = create_job(reel.canonical)
    except ReelURLValidationError as exc:
        return RedirectResponse(url=f"{ROOT_PATH}/?error={str(exc)}", status_code=303)
    return RedirectResponse(url=f"{ROOT_PATH}/?job={job.id}", status_code=303)


@app.get("/manifest.webmanifest")
def manifest():
    prefix = ROOT_PATH
    return JSONResponse(
        {
            "name": "Reel to MD",
            "short_name": "Reel to MD",
            "description": "Turn Instagram Reels into structured Markdown notes.",
            "start_url": f"{prefix}/",
            "scope": f"{prefix}/",
            "display": "standalone",
            "background_color": "#090b10",
            "theme_color": "#111827",
            "icons": [
                {
                    "src": f"{prefix}/static/icon.svg",
                    "sizes": "any",
                    "type": "image/svg+xml",
                    "purpose": "any maskable",
                }
            ],
            "share_target": {
                "action": f"{prefix}/share",
                "method": "POST",
                "enctype": "application/x-www-form-urlencoded",
                "params": {"title": "title", "text": "text", "url": "url"},
            },
        },
        media_type="application/manifest+json",
    )


@app.get("/service-worker.js")
def service_worker():
    return FileResponse(PACKAGE_DIR / "static" / "service-worker.js", media_type="application/javascript")


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    paths = runtime_paths()
    settings = load_settings(paths)
    checks = {
        "setup": bool(settings.get("setup_complete")),
        "database": paths.database_path.exists(),
        "output_writable": os.access(paths.output_dir, os.W_OK),
    }
    status = 200 if all(checks.values()) else 503
    return JSONResponse({"status": "ready" if status == 200 else "not_ready", "checks": checks}, status_code=status)

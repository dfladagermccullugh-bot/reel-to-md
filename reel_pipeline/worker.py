from __future__ import annotations

import logging
import socket
import time

from .jobs import claim_job, process_job


log = logging.getLogger("reelmd.worker")


def run_worker(poll_seconds: float = 2.0, once: bool = False) -> None:
    worker_id = socket.gethostname()
    while True:
        job_id = claim_job(worker_id)
        if job_id:
            log.info("Processing job %s", job_id)
            process_job(job_id)
        elif once:
            return
        else:
            time.sleep(poll_seconds)

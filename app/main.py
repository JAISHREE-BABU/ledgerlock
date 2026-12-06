import time
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import metrics
from app.database import get_db
from app.routers import audit, reconcile, results, upload

BASE_DIR = Path(__file__).resolve().parent.parent

app = FastAPI(title="LedgerLock", version="0.10.0")


@app.middleware("http")
async def track_requests(request: Request, call_next):
    start = time.perf_counter()
    status_code = 500  # used if the request crashes
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        # Use the route template (/results/{result_id}), never the raw URL,
        # so the number of label values stays small.
        route = request.scope.get("route")
        path = getattr(route, "path", "other")
        if path != "/metrics":
            metrics.HTTP_REQUESTS.labels(request.method, path, str(status_code)).inc()
            metrics.HTTP_SECONDS.labels(request.method, path).observe(
                time.perf_counter() - start
            )


app.include_router(upload.router)
app.include_router(reconcile.router)
app.include_router(results.router)
app.include_router(audit.router)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/metrics")
def prometheus_metrics():
    metrics.refresh_open_findings()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
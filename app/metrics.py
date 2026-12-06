"""Prometheus metrics for LedgerLock."""
from prometheus_client import Counter, Gauge, Histogram
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models import ReconciliationResult

STATUSES = [
    "MATCHED",
    "FUZZY_MATCHED",
    "AMOUNT_MISMATCH",
    "DUPLICATE",
    "MISSING_IN_BANK",
    "MISSING_IN_GATEWAY",
]
OPEN_STATUSES = [s for s in STATUSES if s != "MATCHED"]
CORRECTION_ACTIONS = ["STATUS_CHANGED", "RESOLVED", "REOPENED", "NOTE_ADDED"]

UPLOADS = Counter(
    "ledgerlock_uploads_total", "Upload requests by outcome", ["outcome"]
)
ROWS_UPLOADED = Counter(
    "ledgerlock_rows_uploaded_total", "CSV rows saved to the database", ["source"]
)
RECONCILE_RUNS = Counter(
    "ledgerlock_reconciliation_runs_total", "Reconciliation runs completed"
)
FINDINGS = Counter(
    "ledgerlock_reconciliation_findings_total",
    "Findings produced by reconciliation, by status",
    ["status"],
)
RECONCILE_SECONDS = Histogram(
    "ledgerlock_reconciliation_duration_seconds",
    "Time spent in the matching engine",
)
CORRECTIONS = Counter(
    "ledgerlock_corrections_total", "Manual corrections by action", ["action"]
)
OPEN_FINDINGS = Gauge(
    "ledgerlock_open_findings",
    "Unresolved, non-matched findings in the latest run",
    ["status"],
)
HTTP_REQUESTS = Counter(
    "ledgerlock_http_requests_total",
    "HTTP requests",
    ["method", "path", "status"],
)
HTTP_SECONDS = Histogram(
    "ledgerlock_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

# Create every known series at 0, so graphs and rate() queries work from the start.
for _outcome in ("success", "rejected"):
    UPLOADS.labels(outcome=_outcome)
for _source in ("bank", "gateway"):
    ROWS_UPLOADED.labels(source=_source)
for _status in STATUSES:
    FINDINGS.labels(status=_status)
for _status in OPEN_STATUSES:
    OPEN_FINDINGS.labels(status=_status).set(0)
for _action in CORRECTION_ACTIONS:
    CORRECTIONS.labels(action=_action)


def refresh_open_findings() -> None:
    """Set the open-findings gauge from the database (called on each scrape)."""
    counts: dict[str, int] = {}
    try:
        with SessionLocal() as db:
            run_id = db.scalar(
                select(ReconciliationResult.run_id)
                .order_by(ReconciliationResult.id.desc())
                .limit(1)
            )
            if run_id is not None:
                rows = db.execute(
                    select(ReconciliationResult.status, func.count())
                    .where(
                        ReconciliationResult.run_id == run_id,
                        ReconciliationResult.resolved.is_(False),
                        ReconciliationResult.status != "MATCHED",
                    )
                    .group_by(ReconciliationResult.status)
                ).all()
                counts = dict(rows)
    except SQLAlchemyError:
        return  # database unavailable: keep serving the other metrics
    for status in OPEN_STATUSES:
        OPEN_FINDINGS.labels(status=status).set(counts.get(status, 0))
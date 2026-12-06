from prometheus_client import REGISTRY

BANK_OK = "reference,amount,txn_date,description\nTXN1,10.00,2026-11-01,Acme\n"
GATEWAY_OK = "reference,amount,txn_date,status\nTXN1,10.00,2026-11-01,SUCCESS\n"
GATEWAY_DIFF = "reference,amount,txn_date,status\nTXN1,11.00,2026-11-01,SUCCESS\n"


def value(name, **labels):
    """Current value of one metric series (0 if it does not exist yet)."""
    return REGISTRY.get_sample_value(name, labels) or 0.0


def upload(client, gateway=GATEWAY_OK, bank_name="bank.csv"):
    return client.post(
        "/upload",
        files={
            "bank_file": (bank_name, BANK_OK.encode(), "text/csv"),
            "gateway_file": ("gateway.csv", gateway.encode(), "text/csv"),
        },
    )


def test_metrics_endpoint_format(client):
    res = client.get("/metrics")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    assert "ledgerlock_uploads_total" in res.text
    assert "ledgerlock_reconciliation_runs_total" in res.text


def test_upload_and_reconcile_counters(client):
    ok0 = value("ledgerlock_uploads_total", outcome="success")
    bank0 = value("ledgerlock_rows_uploaded_total", source="bank")
    gw0 = value("ledgerlock_rows_uploaded_total", source="gateway")
    runs0 = value("ledgerlock_reconciliation_runs_total")
    matched0 = value("ledgerlock_reconciliation_findings_total", status="MATCHED")
    timed0 = value("ledgerlock_reconciliation_duration_seconds_count")

    assert upload(client).status_code == 201
    assert client.post("/reconcile").status_code == 200

    assert value("ledgerlock_uploads_total", outcome="success") == ok0 + 1
    assert value("ledgerlock_rows_uploaded_total", source="bank") == bank0 + 1
    assert value("ledgerlock_rows_uploaded_total", source="gateway") == gw0 + 1
    assert value("ledgerlock_reconciliation_runs_total") == runs0 + 1
    assert (
        value("ledgerlock_reconciliation_findings_total", status="MATCHED")
        == matched0 + 1
    )
    assert value("ledgerlock_reconciliation_duration_seconds_count") == timed0 + 1


def test_rejected_upload_counted(client):
    before = value("ledgerlock_uploads_total", outcome="rejected")
    assert upload(client, bank_name="bank.txt").status_code == 400
    assert upload(client, gateway="reference,amount\nTXN1,1.00\n").status_code == 422
    assert value("ledgerlock_uploads_total", outcome="rejected") == before + 2


def test_open_findings_gauge_and_corrections(client):
    upload(client, gateway=GATEWAY_DIFF)
    client.post("/reconcile")

    client.get("/metrics")  # a scrape refreshes the gauge
    assert value("ledgerlock_open_findings", status="AMOUNT_MISMATCH") == 1

    page = client.get("/results", params={"status": "AMOUNT_MISMATCH"}).json()
    rid = page["items"][0]["id"]
    resolved0 = value("ledgerlock_corrections_total", action="RESOLVED")
    res = client.patch(f"/results/{rid}", json={"resolved": True})
    assert res.status_code == 200

    client.get("/metrics")
    assert value("ledgerlock_open_findings", status="AMOUNT_MISMATCH") == 0
    assert value("ledgerlock_corrections_total", action="RESOLVED") == resolved0 + 1


def test_http_metrics_use_route_template(client):
    labels = {"method": "PATCH", "path": "/results/{result_id}", "status": "404"}
    before = value("ledgerlock_http_requests_total", **labels)
    client.patch("/results/999999", json={"resolved": True})
    client.patch("/results/888888", json={"resolved": True})
    assert value("ledgerlock_http_requests_total", **labels) == before + 2
    raw = {"method": "PATCH", "path": "/results/999999", "status": "404"}
    assert REGISTRY.get_sample_value("ledgerlock_http_requests_total", raw) is None


def test_unknown_paths_share_one_label(client):
    labels = {"method": "GET", "path": "other", "status": "404"}
    before = value("ledgerlock_http_requests_total", **labels)
    client.get("/no-such-page-1")
    client.get("/no-such-page-2")
    assert value("ledgerlock_http_requests_total", **labels) == before + 2
    raw = {"method": "GET", "path": "/no-such-page-1", "status": "404"}
    assert REGISTRY.get_sample_value("ledgerlock_http_requests_total", raw) is None
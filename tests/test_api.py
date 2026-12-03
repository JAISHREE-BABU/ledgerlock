import pytest
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import BankTransaction, GatewayTransaction

# One planted case of each kind:
#   TXN1 matched (+ duplicated in gateway) | TXN2 amount mismatch
#   TXN3 missing in gateway | TXN4 vs PAY-4 fuzzy | TXN9 missing in bank
BANK = (
    "reference,amount,txn_date,description\n"
    "TXN1,100.00,2026-11-01,Acme\n"
    "TXN2,50.00,2026-11-02,Beta\n"
    "TXN3,75.00,2026-11-03,Gamma\n"
    "TXN4,20.00,2026-11-04,Delta\n"
)
GATEWAY = (
    "reference,amount,txn_date,status\n"
    "TXN1,100.00,2026-11-01,SUCCESS\n"
    "TXN2,55.00,2026-11-02,SUCCESS\n"
    "PAY-4,20.00,2026-11-05,SUCCESS\n"
    "TXN9,10.00,2026-11-06,SUCCESS\n"
    "TXN1,100.00,2026-11-01,SUCCESS\n"
)


def upload(client, bank=BANK, gateway=GATEWAY, bank_name="bank.csv"):
    return client.post(
        "/upload",
        files={
            "bank_file": (bank_name, bank.encode(), "text/csv"),
            "gateway_file": ("gateway.csv", gateway.encode(), "text/csv"),
        },
    )


def count(model):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


def first_id(client, status):
    items = client.get("/results", params={"status": status}).json()["items"]
    return items[0]["id"]


@pytest.fixture
def reconciled(client):
    assert upload(client).status_code == 201
    res = client.post("/reconcile")
    assert res.status_code == 200
    return res.json()


# ---------- health ----------

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_health_db(client):
    body = client.get("/health/db").json()
    assert body == {"status": "ok", "database": "connected"}


# ---------- upload ----------

def test_upload_ok(client):
    res = upload(client)
    assert res.status_code == 201
    body = res.json()
    assert (body["bank_rows"], body["gateway_rows"]) == (4, 5)
    assert len(body["batch_id"]) == 36


def test_upload_rejects_non_csv(client):
    res = upload(client, bank_name="bank.txt")
    assert res.status_code == 400
    assert res.json()["detail"] == "Only .csv files are accepted"


def test_upload_bad_gateway_saves_nothing(client):
    res = upload(client, gateway="reference,amount\nTXN1,1.00\n")
    assert res.status_code == 422
    assert "missing column" in res.json()["detail"]
    assert count(BankTransaction) == 0  # the good bank file was not saved either
    assert count(GatewayTransaction) == 0


# ---------- reconcile ----------

def test_reconcile_without_data(client):
    res = client.post("/reconcile")
    assert res.status_code == 404
    assert res.json()["detail"] == "No uploaded data found. Call POST /upload first."


def test_reconcile_unknown_batch(client):
    res = client.post("/reconcile", params={"batch_id": "nope"})
    assert res.status_code == 404
    assert res.json()["detail"] == "Batch not found"


def test_reconcile_summary(reconciled):
    assert reconciled["total"] == 6
    assert reconciled["summary"] == {
        "MATCHED": 1,
        "DUPLICATE": 1,
        "AMOUNT_MISMATCH": 1,
        "FUZZY_MATCHED": 1,
        "MISSING_IN_GATEWAY": 1,
        "MISSING_IN_BANK": 1,
    }


# ---------- results ----------

def test_results_empty(client):
    body = client.get("/results").json()
    assert body["total"] == 0
    assert body["run_id"] is None
    assert body["items"] == []


def test_results_latest_run_and_filter(client, reconciled):
    page = client.get("/results").json()
    assert page["total"] == 6
    assert page["run_id"] == reconciled["run_id"]

    only = client.get("/results", params={"status": "MISSING_IN_BANK"}).json()
    assert only["total"] == 1
    assert only["items"][0]["gateway_reference"] == "TXN9"
    assert only["items"][0]["bank_reference"] is None

    second = client.post("/reconcile").json()  # a second run
    assert second["run_id"] != reconciled["run_id"]
    assert client.get("/results").json()["run_id"] == second["run_id"]


def test_results_invalid_status(client):
    assert client.get("/results", params={"status": "BANANA"}).status_code == 422


def test_results_pagination(client, reconciled):
    page = client.get("/results", params={"limit": 4, "offset": 4}).json()
    assert page["total"] == 6
    assert len(page["items"]) == 2


# ---------- PATCH + audit ----------

def test_patch_resolve_writes_audit(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(
        f"/results/{rid}",
        json={"resolved": True, "note": "Confirmed with finance", "actor": "alice"},
    )
    assert res.status_code == 200
    assert res.json()["resolved"] is True
    assert res.json()["status"] == "AMOUNT_MISMATCH"

    audit = client.get("/audit", params={"result_id": rid}).json()
    assert audit["total"] == 1
    entry = audit["items"][0]
    assert entry["action"] == "RESOLVED"
    assert entry["actor"] == "alice"
    assert entry["old_value"] == {"resolved": False}
    assert entry["new_value"] == {"resolved": True, "note": "Confirmed with finance"}

    assert client.get("/results", params={"resolved": "true"}).json()["total"] == 1


def test_patch_status_requires_note(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(f"/results/{rid}", json={"status": "MATCHED"})
    assert res.status_code == 422
    assert res.json()["detail"] == "A note is required when changing the status"
    assert client.get("/audit").json()["total"] == 0
    assert client.get("/results", params={"status": "AMOUNT_MISMATCH"}).json()["total"] == 1


def test_patch_status_with_note(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    client.patch(f"/results/{rid}", json={"resolved": True, "actor": "alice"})
    res = client.patch(
        f"/results/{rid}",
        json={"status": "MATCHED", "note": "Gateway fee", "actor": "alice"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "MATCHED"

    items = client.get("/audit", params={"result_id": rid}).json()["items"]
    assert [i["action"] for i in items] == ["STATUS_CHANGED", "RESOLVED"]  # newest first
    assert items[0]["old_value"] == {"status": "AMOUNT_MISMATCH"}
    assert items[0]["new_value"] == {"status": "MATCHED", "note": "Gateway fee"}


def test_patch_invalid_status(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(f"/results/{rid}", json={"status": "BANANA", "note": "x"})
    assert res.status_code == 422


def test_patch_unknown_id(client):
    res = client.patch("/results/999999", json={"resolved": True})
    assert res.status_code == 404
    assert res.json()["detail"] == "Result not found"


def test_patch_empty_body(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(f"/results/{rid}", json={})
    assert res.status_code == 422
    assert res.json()["detail"] == "Send at least one of: status, resolved, note"


def test_patch_extra_field_rejected(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(f"/results/{rid}", json={"resolved": True, "hacker": 1})
    assert res.status_code == 422


def test_patch_without_change_writes_no_audit(client, reconciled):
    rid = first_id(client, "AMOUNT_MISMATCH")
    res = client.patch(f"/results/{rid}", json={"resolved": False})  # already False
    assert res.status_code == 200
    assert client.get("/audit").json()["total"] == 0


def test_audit_filter_by_result(client, reconciled):
    a = first_id(client, "AMOUNT_MISMATCH")
    b = first_id(client, "MISSING_IN_BANK")
    client.patch(f"/results/{a}", json={"resolved": True})
    client.patch(f"/results/{b}", json={"resolved": True})
    assert client.get("/audit").json()["total"] == 2
    assert client.get("/audit", params={"result_id": a}).json()["total"] == 1


# ---------- hostile input ----------

def test_hostile_references_are_stored_as_plain_data(client):
    xss = "<script>alert(1)</script>"
    sql = "'; DROP TABLE bank_transactions;--"
    bank = f"reference,amount,txn_date,description\n{xss},10.00,2026-11-01,x\n{sql},20.00,2026-11-01,y\n"
    gateway = f"reference,amount,txn_date,status\n{xss},10.00,2026-11-01,SUCCESS\n{sql},20.00,2026-11-01,SUCCESS\n"
    assert upload(client, bank, gateway).status_code == 201
    assert client.post("/reconcile").json()["summary"] == {"MATCHED": 2}

    page = client.get("/results").json()  # the tables still exist
    assert page["total"] == 2
    assert {i["bank_reference"] for i in page["items"]} == {xss, sql}
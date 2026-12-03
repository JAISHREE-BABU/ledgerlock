from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from app.services.matcher import Txn, reconcile

BASE = date(2026, 11, 1)


def t(id, ref, amount, offset=0):
    return Txn(id, ref, Decimal(amount), BASE + timedelta(days=offset))


def statuses(drafts):
    return Counter(d.status for d in drafts)


def test_exact_match():
    out = reconcile([t(1, "A1", "10.00")], [t(1, "A1", "10.00")])
    assert statuses(out) == {"MATCHED": 1}
    assert (out[0].bank_id, out[0].gateway_id) == (1, 1)


def test_amount_mismatch():
    out = reconcile([t(1, "A1", "10.00")], [t(1, "A1", "10.50")])
    assert statuses(out) == {"AMOUNT_MISMATCH": 1}
    assert "A1" in out[0].reason


def test_missing_in_gateway():
    out = reconcile([t(1, "A1", "10.00")], [])
    assert statuses(out) == {"MISSING_IN_GATEWAY": 1}
    assert out[0].gateway_id is None


def test_missing_in_bank():
    out = reconcile([], [t(1, "A1", "10.00")])
    assert statuses(out) == {"MISSING_IN_BANK": 1}
    assert out[0].bank_id is None


def test_fuzzy_within_one_day():
    out = reconcile([t(1, "B2", "20.00", 0)], [t(1, "X9", "20.00", 1)])
    assert statuses(out) == {"FUZZY_MATCHED": 1}
    assert (out[0].bank_id, out[0].gateway_id) == (1, 1)


def test_fuzzy_rejects_two_days():
    out = reconcile([t(1, "B2", "20.00", 0)], [t(1, "X9", "20.00", 2)])
    assert statuses(out) == {"MISSING_IN_GATEWAY": 1, "MISSING_IN_BANK": 1}


def test_fuzzy_requires_equal_amount():
    out = reconcile([t(1, "B2", "20.00")], [t(1, "X9", "20.01")])
    assert statuses(out) == {"MISSING_IN_GATEWAY": 1, "MISSING_IN_BANK": 1}


def test_fuzzy_is_one_to_one():
    bank = [t(1, "B1", "20.00"), t(2, "B2", "20.00")]
    out = reconcile(bank, [t(1, "X1", "20.00")])
    assert statuses(out) == {"FUZZY_MATCHED": 1, "MISSING_IN_GATEWAY": 1}
    fuzzy = next(d for d in out if d.status == "FUZZY_MATCHED")
    assert fuzzy.bank_id == 1


def test_fuzzy_prefers_closest_date():
    gateway = [t(1, "X1", "20.00", 1), t(2, "X2", "20.00", 0)]
    out = reconcile([t(1, "B1", "20.00", 0)], gateway)
    fuzzy = next(d for d in out if d.status == "FUZZY_MATCHED")
    left_over = next(d for d in out if d.status == "MISSING_IN_BANK")
    assert fuzzy.gateway_id == 2
    assert left_over.gateway_id == 1


def test_duplicate_in_gateway():
    gateway = [t(1, "A1", "10.00"), t(2, "A1", "10.00")]
    out = reconcile([t(1, "A1", "10.00")], gateway)
    assert statuses(out) == {"MATCHED": 1, "DUPLICATE": 1}
    dup = next(d for d in out if d.status == "DUPLICATE")
    assert dup.gateway_id == 2
    assert dup.bank_id is None


def test_duplicate_in_bank():
    bank = [t(1, "A1", "10.00"), t(2, "A1", "10.00")]
    out = reconcile(bank, [t(1, "A1", "10.00")])
    assert statuses(out) == {"MATCHED": 1, "DUPLICATE": 1}
    dup = next(d for d in out if d.status == "DUPLICATE")
    assert dup.bank_id == 2
    assert dup.gateway_id is None


def test_empty_inputs():
    assert reconcile([], []) == []
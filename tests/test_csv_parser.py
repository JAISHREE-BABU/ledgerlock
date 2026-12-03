from datetime import date
from decimal import Decimal

import pytest

from app.services.csv_parser import CSVParseError, parse_bank_csv, parse_gateway_csv

BANK_HEADER = "reference,amount,txn_date,description\n"
GATEWAY_HEADER = "reference,amount,txn_date,status\n"


def test_valid_bank_file():
    raw = (BANK_HEADER + "TXN1,10.5,2026-11-01,Acme Ltd\n").encode()
    assert parse_bank_csv(raw) == [
        {
            "reference": "TXN1",
            "amount": Decimal("10.50"),
            "txn_date": date(2026, 11, 1),
            "description": "Acme Ltd",
        }
    ]


def test_gateway_status_is_uppercased():
    raw = (GATEWAY_HEADER + "TXN1,10.00,2026-11-01,success\n").encode()
    assert parse_gateway_csv(raw)[0]["status"] == "SUCCESS"


def test_utf8_bom_is_accepted():
    raw = ("\ufeff" + BANK_HEADER + "TXN1,1.00,2026-11-01,x\n").encode("utf-8")
    assert len(parse_bank_csv(raw)) == 1


def test_missing_column():
    with pytest.raises(CSVParseError, match="missing column"):
        parse_bank_csv(b"a,b\n1,2\n")


def test_empty_file():
    with pytest.raises(CSVParseError, match="file is empty"):
        parse_bank_csv(b"")


def test_header_only():
    with pytest.raises(CSVParseError, match="no rows"):
        parse_bank_csv(BANK_HEADER.encode())


def test_non_utf8_file():
    with pytest.raises(CSVParseError, match="not valid UTF-8"):
        parse_bank_csv(b"\xff\xfe\x00\x01")


@pytest.mark.parametrize(
    "line, message",
    [
        ("TXN1,abc,2026-11-01,x", "amount is not a number"),
        ("TXN1,NaN,2026-11-01,x", "amount is out of range"),
        ("TXN1,99999999999.00,2026-11-01,x", "amount is out of range"),
        ("TXN1,10.00,28/11/2026,x", "txn_date must look like"),
        (",10.00,2026-11-01,x", "reference is empty"),
        ("X" * 65 + ",10.00,2026-11-01,x", "longer than 64"),
    ],
)
def test_bad_rows_are_rejected(line, message):
    with pytest.raises(CSVParseError, match=message):
        parse_bank_csv((BANK_HEADER + line + "\n").encode())
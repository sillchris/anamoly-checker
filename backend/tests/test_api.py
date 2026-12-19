from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.main import app
from app.models import Transaction

client = TestClient(app)

SAMPLE = [
    Transaction(1, "Acme Corp", Decimal("100.50"), date(2026, 1, 15)),
    Transaction(2, "Atlas Freight", Decimal("3200.00"), date(2026, 2, 1)),
]


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_transactions_returns_amounts_as_strings(monkeypatch):
    monkeypatch.setattr("app.api.routes.fetch_transactions", lambda **kwargs: SAMPLE)

    response = client.get("/transactions")

    assert response.status_code == 200
    assert response.json() == [
        {"id": 1, "vendor": "Acme Corp", "amount": "100.50", "posted": "2026-01-15"},
        {"id": 2, "vendor": "Atlas Freight", "amount": "3200.00", "posted": "2026-02-01"},
    ]


def test_filters_are_passed_to_the_database_layer(monkeypatch):
    captured = {}

    def fake_fetch(**kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr("app.api.routes.fetch_transactions", fake_fetch)

    response = client.get(
        "/transactions", params={"vendor": "Acme Corp", "start": "2026-01-01"}
    )

    assert response.status_code == 200
    assert response.json() == []
    assert captured == {"vendor": "Acme Corp", "start": date(2026, 1, 1), "end": None}


def test_limit_caps_the_number_of_results(monkeypatch):
    monkeypatch.setattr("app.api.routes.fetch_transactions", lambda **kwargs: SAMPLE)

    response = client.get("/transactions", params={"limit": 1})

    assert [row["id"] for row in response.json()] == [1]


def test_limit_must_be_positive():
    response = client.get("/transactions", params={"limit": 0})

    assert response.status_code == 422


ANOMALY_SAMPLE = [
    Transaction(1, "Acme Corp", Decimal("123.45"), date(2026, 1, 15)),
    Transaction(2, "Acme Corp", Decimal("123.45"), date(2026, 1, 15)),
    Transaction(3, "Atlas Freight", Decimal("5000.00"), date(2026, 3, 1)),
]


def test_anomalies_combines_all_rules(monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.fetch_transactions", lambda **kwargs: ANOMALY_SAMPLE
    )

    response = client.get("/anomalies")

    assert response.status_code == 200
    assert [(r["id"], r["rule"]) for r in response.json()] == [
        (2, "duplicate"),
        (3, "round_number"),
    ]
    assert response.json()[1]["amount"] == "5000.00"


def test_anomalies_can_be_limited_to_one_rule(monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.fetch_transactions", lambda **kwargs: ANOMALY_SAMPLE
    )

    response = client.get("/anomalies", params={"rule": "round_number"})

    assert [r["id"] for r in response.json()] == [3]


def test_anomalies_can_be_filtered_by_date(monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.fetch_transactions", lambda **kwargs: ANOMALY_SAMPLE
    )

    response = client.get("/anomalies", params={"start": "2026-02-01"})

    assert [r["id"] for r in response.json()] == [3]


def test_anomalies_rejects_an_unknown_rule():
    response = client.get("/anomalies", params={"rule": "magic"})

    assert response.status_code == 422


def test_benford_needs_enough_data(monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.fetch_transactions", lambda **kwargs: ANOMALY_SAMPLE
    )

    response = client.get("/anomalies/benford")

    assert response.status_code == 422
    assert "at least" in response.json()["detail"]


VALID_CSV = b"id,vendor,amount,posted\n1,Acme Corp,100.50,2026-01-15\n2,Atlas,3200.00,2026-02-01\n"


def upload(content: bytes):
    return client.post("/upload", files={"file": ("ledger.csv", content, "text/csv")})


def test_upload_reports_inserted_and_skipped_rows(monkeypatch):
    monkeypatch.setattr("app.api.routes.insert_transactions", lambda txns: 1)

    response = upload(VALID_CSV)

    assert response.status_code == 200
    assert response.json() == {"rows_in_file": 2, "inserted": 1, "skipped_existing": 1}


def test_upload_passes_parsed_transactions_to_the_database_layer(monkeypatch):
    received = []

    def fake_insert(txns):
        received.extend(txns)
        return len(txns)

    monkeypatch.setattr("app.api.routes.insert_transactions", fake_insert)

    upload(VALID_CSV)

    assert [(t.id, t.amount) for t in received] == [(1, Decimal("100.50")), (2, Decimal("3200.00"))]


def test_upload_rejects_invalid_rows_and_stores_nothing(monkeypatch):
    def fail_if_called(txns):
        raise AssertionError("nothing should be stored for an invalid file")

    monkeypatch.setattr("app.api.routes.insert_transactions", fail_if_called)

    response = upload(b"id,vendor,amount,posted\n1,Acme,abc,2026-01-15\n")

    assert response.status_code == 422
    assert response.json()["detail"]["errors"] == ["line 2: amount must be a number"]


def test_upload_rejects_files_that_are_too_large(monkeypatch):
    monkeypatch.setattr("app.api.routes.MAX_UPLOAD_BYTES", 10)

    response = upload(VALID_CSV)

    assert response.status_code == 413


def test_upload_rejects_non_utf8_files():
    response = upload(b"id,vendor,amount,posted\n1,Caf\xe9,100,2026-01-15\n")

    assert response.status_code == 422
    assert response.json()["detail"] == "File must be UTF-8 text"


def test_cors_allows_the_dev_front_end():
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
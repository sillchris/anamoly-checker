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

    response = client.get("/transactions", params={"vendor": "Acme Corp", "start": "2026-01-01"})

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

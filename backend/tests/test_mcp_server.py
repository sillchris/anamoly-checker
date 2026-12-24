from datetime import date
from decimal import Decimal

import pytest

pytest.importorskip("mcp")

from app.mcp_server import build_outlier_report  # noqa: E402
from app.models import Transaction  # noqa: E402


def make_ledger() -> list[Transaction]:
    """Two vendors with tight pricing, each with one planted outlier."""
    txns: list[Transaction] = []
    for i in range(10):
        txns.append(Transaction(i, "Cheap Co", Decimal(100 + i), date(2026, 1, 1 + i)))
        txns.append(Transaction(100 + i, "Pricey Co", Decimal(5000 + i), date(2026, 2, 1 + i)))
    txns.append(Transaction(200, "Cheap Co", Decimal("5004"), date(2026, 1, 20)))
    txns.append(Transaction(201, "Pricey Co", Decimal("90000"), date(2026, 2, 20)))
    return txns


def test_reports_every_flag_with_totals_and_vendor_counts():
    report = build_outlier_report(make_ledger())

    assert report["total_flagged"] == 2
    assert report["returned"] == 2
    assert report["flagged_by_vendor"] == {"cheap co": 1, "pricey co": 1}
    assert [a["id"] for a in report["anomalies"]] == [201, 200]  # largest first


def test_each_flag_has_the_fields_an_agent_needs():
    flag = build_outlier_report(make_ledger())["anomalies"][0]

    assert flag == {
        "id": 201,
        "vendor": "Pricey Co",
        "amount": "90000",
        "posted": "2026-02-20",
        "reason": flag["reason"],
    }
    assert "outside" in flag["reason"]


def test_vendor_filter_ignores_case_and_spacing():
    report = build_outlier_report(make_ledger(), vendor="  cheap   CO ")

    assert [a["id"] for a in report["anomalies"]] == [200]
    assert report["total_flagged"] == 1


def test_unknown_vendor_points_the_agent_to_list_vendors():
    with pytest.raises(ValueError, match="list_vendors"):
        build_outlier_report(make_ledger(), vendor="Nobody Inc")


def test_date_filters_are_inclusive():
    report = build_outlier_report(make_ledger(), start_date="2026-02-01")

    assert [a["id"] for a in report["anomalies"]] == [201]

    report = build_outlier_report(make_ledger(), end_date="2026-01-20")

    assert [a["id"] for a in report["anomalies"]] == [200]


def test_bad_date_gives_a_readable_error():
    with pytest.raises(ValueError, match="start_date must be a date"):
        build_outlier_report(make_ledger(), start_date="March 1st")


def test_limit_cuts_the_list_but_not_the_total():
    report = build_outlier_report(make_ledger(), limit=1)

    assert report["total_flagged"] == 2
    assert report["returned"] == 1
    assert len(report["anomalies"]) == 1


def test_limit_is_clamped_to_a_sane_range():
    assert build_outlier_report(make_ledger(), limit=0)["returned"] == 1
    assert build_outlier_report(make_ledger(), limit=10_000)["returned"] == 2


def test_empty_ledger():
    report = build_outlier_report([])

    assert report == {
        "total_flagged": 0,
        "returned": 0,
        "flagged_by_vendor": {},
        "anomalies": [],
    }


def test_duplicate_report_flags_the_later_copy():
    from app.mcp_server import build_anomaly_report

    txns = make_ledger() + [
        Transaction(300, "Cheap Co", Decimal("105"), date(2026, 1, 6)),
    ]
    report = build_anomaly_report(txns, "duplicate")

    assert [a["id"] for a in report["anomalies"]] == [300]
    assert "duplicate of transaction" in report["anomalies"][0]["reason"]


def test_round_number_report_shows_the_unit():
    from app.mcp_server import build_anomaly_report

    txns = make_ledger() + [Transaction(300, "Cheap Co", Decimal("5000"), date(2026, 3, 1))]
    report = build_anomaly_report(txns, "round_number", vendor="Cheap Co")

    assert [a["id"] for a in report["anomalies"]] == [300]
    assert "exact multiple" in report["anomalies"][0]["reason"]


def test_benford_needs_enough_amounts():
    from app.mcp_server import build_benford_report

    with pytest.raises(ValueError, match="at least 100"):
        build_benford_report(make_ledger())


def test_benford_report_shape():
    from app.mcp_server import build_benford_report

    txns = [
        Transaction(i, "Big Co", Decimal(f"{1 + i % 9}{i % 7}0.55"), date(2026, 1, 1))
        for i in range(200)
    ]
    report = build_benford_report(txns)

    assert report["sample_size"] == 200
    assert len(report["digits"]) == 9
    assert report["conformity"] in {"close", "acceptable", "marginal", "nonconforming"}
    assert isinstance(report["flagged"], bool)


def test_benford_unknown_vendor():
    from app.mcp_server import build_benford_report

    with pytest.raises(ValueError, match="list_vendors"):
        build_benford_report(make_ledger(), vendor="Nobody Inc")


def test_vendor_report_includes_the_total():
    from app.mcp_server import build_vendor_report

    report = build_vendor_report([("Acme", 2), ("Zed", 3)])

    assert report["total_vendors"] == 2
    assert report["vendors"] == [
        {"vendor": "Acme", "transactions": 2},
        {"vendor": "Zed", "transactions": 3},
    ]


def test_ledger_wide_benford_names_the_vendor_that_is_off():
    from app.mcp_server import build_benford_report

    natural = [
        Transaction(
            i, "Natural Co", Decimal(str(round(10 ** (1 + 2 * i / 301), 2))), date(2026, 1, 1)
        )
        for i in range(300)
    ]
    rigged = [
        Transaction(1000 + i, "Rigged Co", Decimal(f"4{800 + i}.10"), date(2026, 1, 1))
        for i in range(120)
    ]
    report = build_benford_report(natural + rigged)

    worst = report["vendors_most_off_benford"][0]
    assert worst["vendor"] == "Rigged Co"
    assert worst["flagged"] is True


def test_single_vendor_benford_has_no_breakdown():
    from app.mcp_server import build_benford_report

    txns = [
        Transaction(i, "Big Co", Decimal(f"{1 + i % 9}{i % 7}0.55"), date(2026, 1, 1))
        for i in range(200)
    ]

    assert "vendors_most_off_benford" not in build_benford_report(txns, vendor="Big Co")

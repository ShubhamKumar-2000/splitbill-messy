import os

import pytest
from fastapi.testclient import TestClient

from app.config import currency_label, database_path
from app.currency_utils import as_money, round_rupees, to_cents, to_float
from app.exceptions import swallow
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload
from app.routes_expenses import _check_expense
from app.routes_groups import _require_name
from app.settlement_engine import split_cents


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "test.db"))
    return TestClient(create_app())


def test_config_and_models(monkeypatch):
    monkeypatch.delenv("SPLITBILL_DB", raising=False)
    monkeypatch.setenv("DB_PATH", "alt.db")
    assert database_path() == "alt.db"
    monkeypatch.setenv("SPLITBILL_DB", "main.db")
    assert database_path() == "main.db"

    monkeypatch.delenv("SPLITBILL_CURRENCY", raising=False)
    monkeypatch.setenv("CURRENCY", "INR")
    assert currency_label() == "INR"
    monkeypatch.setenv("SPLITBILL_CURRENCY", "Rs")
    assert currency_label() == "Rs"

    assert group_payload(1, "Trip", ("Asha",)) == {
        "id": 1,
        "name": "Trip",
        "participants": ["Asha"],
    }
    assert expense_payload(2, "Asha", "10.00", "tea", ("Asha",)) == {
        "id": 2,
        "payer": "Asha",
        "amount": "10.00",
        "description": "tea",
        "participants": ["Asha"],
    }
    assert transfer_payload("Dev", "Asha", "5.00") == {
        "from": "Dev",
        "to": "Asha",
        "amount": "5.00",
    }


def test_currency_utils_and_swallow():
    assert to_cents("12.34") == 1234
    assert to_float("12.34") == 12.34
    assert round_rupees("12.34") == 12.34
    assert as_money("12.30") == "12.30"
    assert as_money(1230) == "12.30"
    assert as_money(12.34) == "12.34"

    with pytest.raises(ValueError):
        to_cents(1234)
    with pytest.raises(ValueError):
        to_cents("12.3")
    with pytest.raises(TypeError):
        as_money(True)

    @swallow
    def boom():
        raise RuntimeError("unexpected")

    @swallow
    def overflow():
        raise OverflowError("too big")

    assert boom().status_code == 500
    assert overflow().status_code == 422


def test_spec_example_and_apostrophe_names(client):
    res = client.post(
        "/groups",
        json={"name": "O'Brien's Dinner", "participants": ["Dev", "Rhea", "Asha", "O'Brien"]},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["participants"] == ["Dev", "Rhea", "Asha", "O'Brien"]
    gid = data["id"]

    assert client.get(f"/groups/{gid}").json() == data
    assert client.get("/groups/999").status_code == 404
    assert client.get(f"/groups/{1 << 65}/settlement").status_code == 404
    assert client.get(f"/groups/{-(1 << 65)}/settlement").status_code == 404

    exp = client.post(
        f"/groups/{gid}/expenses",
        json={
            "payer": "Asha",
            "amount": "100.00",
            "description": "dinner",
            "participants": ["Dev", "Rhea", "Asha"],
        },
    )
    assert exp.status_code == 201

    settlement = client.get(f"/groups/{gid}/settlement")
    assert settlement.status_code == 200
    assert settlement.json() == {
        "transfers": [
            {"from": "Dev", "to": "Asha", "amount": "34.00"},
            {"from": "Rhea", "to": "Asha", "amount": "33.00"},
        ]
    }
    summary = client.get(f"/groups/{gid}/summary")
    assert summary.status_code == 200
    assert "Dev pays Asha Rs 34.00" in summary.json()["summary"]


def test_omitted_participants_paise_split_and_self_only(client):
    gid = client.post(
        "/groups",
        json={"name": "Coffee", "participants": ["Dev", "Rhea", "Asha"]},
    ).json()["id"]

    assert client.get(f"/groups/{gid}/summary").json() == {"summary": "Coffee is settled"}

    res = client.post(
        f"/groups/{gid}/expenses",
        json={"payer": "Asha", "amount": "10.50"},
    )
    assert res.status_code == 201
    assert res.json()["description"] == ""
    assert res.json()["participants"] == ["Dev", "Rhea", "Asha"]
    assert client.get(f"/groups/{gid}/settlement").json() == {
        "transfers": [
            {"from": "Dev", "to": "Asha", "amount": "3.50"},
            {"from": "Rhea", "to": "Asha", "amount": "3.50"},
        ]
    }

    solo_gid = client.post(
        "/groups",
        json={"name": "Solo", "participants": ["Asha", "Dev"]},
    ).json()["id"]
    client.post(
        f"/groups/{solo_gid}/expenses",
        json={"payer": "Asha", "amount": "20.00", "description": "snack", "participants": ["Asha"]},
    )
    assert client.get(f"/groups/{solo_gid}/settlement").json() == {"transfers": []}


def test_multi_party_settlement_and_split_cents_edge_cases(client):
    assert split_cents(1001, ["A", "B", "C"]) == [334, 334, 333]
    with pytest.raises(ValueError):
        split_cents(100, [])

    gid = client.post(
        "/groups",
        json={"name": "Weekend", "participants": ["Asha", "Dev", "Rhea", "Kabir"]},
    ).json()["id"]
    client.post(
        f"/groups/{gid}/expenses",
        json={
            "payer": "Asha",
            "amount": "40.00",
            "description": "lunch",
            "participants": ["Asha", "Dev", "Rhea", "Kabir"],
        },
    )
    client.post(
        f"/groups/{gid}/expenses",
        json={
            "payer": "Dev",
            "amount": "20.00",
            "description": "snacks",
            "participants": ["Rhea", "Kabir"],
        },
    )
    assert client.get(f"/groups/{gid}/settlement").json() == {
        "transfers": [
            {"from": "Rhea", "to": "Asha", "amount": "20.00"},
            {"from": "Kabir", "to": "Asha", "amount": "10.00"},
            {"from": "Kabir", "to": "Dev", "amount": "10.00"},
        ]
    }


def test_validation_rejects_bad_inputs(client):
    with pytest.raises(ValueError):
        _require_name("not-a-dict")
    with pytest.raises(ValueError):
        _check_expense("not-a-dict", ["Asha"])

    for bad_group in [
        {"name": "   ", "participants": ["Asha"]},
        {"name": "Trip", "participants": []},
        {"name": "Trip", "participants": [""]},
        {"name": "Trip", "participants": ["Asha", "Asha"]},
    ]:
        assert client.post("/groups", json=bad_group).status_code in (400, 422)

    gid = client.post(
        "/groups",
        json={"name": "Trip", "participants": ["Asha", "Dev"]},
    ).json()["id"]
    assert client.post(
        "/groups/999/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "x"},
    ).status_code == 404
    assert client.get("/groups/999/settlement").status_code == 404
    assert client.get("/groups/999/summary").status_code == 404

    for bad_expense in [
        {"payer": "", "amount": "10.00", "description": "x"},
        {"payer": "Ghost", "amount": "10.00", "description": "x"},
        {"payer": "Asha", "amount": "0.00", "description": "x"},
        {"payer": "Asha", "amount": "-5.00", "description": "x"},
        {"payer": "Asha", "amount": "10.5", "description": "x"},
        {"payer": "Asha", "amount": 10, "description": "x"},
        {"payer": "Asha", "amount": "10.00", "description": 123},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": []},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": ["Ghost"]},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": ["Asha", "Asha"]},
    ]:
        assert client.post(f"/groups/{gid}/expenses", json=bad_expense).status_code in (400, 422)

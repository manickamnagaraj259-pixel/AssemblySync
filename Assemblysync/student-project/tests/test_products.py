import pytest
from fastapi.testclient import TestClient

from app.main import app
from engine.catalog import validate_product

client = TestClient(app)

PHONE = {
    "title": "Test phone XYZ",
    "machines": ["CNC", "SMT", "Test"],
    "parts": [
        {"id": "Frame", "steps": [{"CNC": 6}, {"Test": 2}]},
        {"id": "Mainboard", "steps": [{"SMT": 5}, {"Test": 3}]},
        {"id": "Camera", "steps": [{"Test": 2}, {"SMT": 3}]},
    ],
    "assembly": {"time": 8},
}


@pytest.fixture
def phone():
    res = client.post("/api/scenarios", json=PHONE)
    assert res.status_code == 200, res.text
    name = res.json()["name"]
    yield name
    client.delete(f"/api/scenarios/{name}")


def test_save_lists_and_runs(phone):
    assert phone == "test-phone-xyz"
    listed = {s["name"]: s for s in client.get("/api/scenarios").json()}
    assert listed[phone]["custom"] and listed[phone]["parts"] == 3
    state = client.post("/api/run", json={"scenario": phone}).json()
    assert "sim" in state
    done = client.post("/api/repair", json={"scenario": phone, "rules": state["rules"], "mode": "all"}).json()
    assert done["sim"]["completed"]


def test_delete(phone):
    assert client.delete(f"/api/scenarios/{phone}").status_code == 200
    assert client.get(f"/api/scenarios/{phone}").status_code == 404


def test_builtin_name_gets_unique_slug():
    res = client.post("/api/scenarios", json=dict(PHONE, title="Main"))
    assert res.json()["name"] == "main-2"
    client.delete("/api/scenarios/main-2")


def test_edit_own_product_in_place(phone):
    edited = dict(PHONE, title="Renamed phone", assembly={"time": 20})
    assert client.put(f"/api/scenarios/{phone}", json=edited).json()["name"] == phone
    got = client.get(f"/api/scenarios/{phone}").json()
    assert got["title"] == "Renamed phone" and got["assembly"]["time"] == 20


def test_edit_builtin_then_reset():
    original = client.get("/api/scenarios/toy").json()
    assert original["edited"] is False
    assert client.delete("/api/scenarios/toy").status_code == 422  # nothing to reset
    change = {
        "title": "Toy, slower",
        "machines": original["machines"],
        "parts": [{"id": p["id"], "steps": p["steps"]} for p in original["parts"]],
        "assembly": {"time": 5},
    }
    assert client.put("/api/scenarios/toy", json=change).status_code == 200
    edited = client.get("/api/scenarios/toy").json()
    assert edited["edited"] and edited["title"] == "Toy, slower"
    assert client.delete("/api/scenarios/toy").json()["result"] == "reset"
    assert client.get("/api/scenarios/toy").json()["title"] == original["title"]


def test_update_unknown_404():
    assert client.put("/api/scenarios/nope", json=PHONE).status_code == 404


@pytest.mark.parametrize("change, message", [
    ({"title": ""}, "product needs a name"),
    ({"machines": []}, "at least one station"),
    ({"machines": ["A", "A"]}, "same name"),
    ({"parts": []}, "at least one part"),
    ({"parts": [{"id": "X", "steps": []}]}, "X needs at least one step"),
    ({"parts": [{"id": "X", "steps": [{"Laser": 3}]}]}, "not in the list"),
    ({"parts": [{"id": "X", "steps": [{"CNC": 0}]}]}, "between 1 and"),
    ({"parts": [{"id": "X", "steps": [{"CNC": "abc"}]}]}, "whole number"),
    ({"parts": [{"id": "X", "steps": [{"CNC": 2}]}, {"id": "X", "steps": [{"CNC": 2}]}]}, "Two parts"),
])
def test_validation_messages(change, message):
    with pytest.raises(ValueError, match=message):
        validate_product({**PHONE, **change})

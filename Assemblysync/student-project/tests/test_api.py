from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_scenarios_list():
    names = [s["name"] for s in client.get("/api/scenarios").json()]
    assert "toy" in names


def test_unknown_scenario_404():
    assert client.get("/api/scenarios/nope").status_code == 404
    assert client.post("/api/run", json={"scenario": "nope"}).status_code == 404


def test_run_and_repair_toy():
    first = client.post("/api/run", json={"scenario": "toy"}).json()
    assert first["sim"]["completed"] is False
    assert first["sim"]["freeze_time"] == 3
    assert len(first["cycle"]) == 2
    rules = []
    state = first
    for _ in range(5):
        state = client.post("/api/repair", json={"scenario": "toy", "rules": rules}).json()
        rules = state["rules"]
        if state["sim"]["completed"]:
            break
    assert state["sim"]["completed"]
    assert state["sim"]["total_idle"] == 4
    assert state["sim"]["makespan"] == 11


def test_index_served():
    assert client.get("/").status_code == 200

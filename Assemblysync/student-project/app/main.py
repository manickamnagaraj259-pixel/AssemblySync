"""AssemblySync web API + static page.

Run: .venv\\Scripts\\python -m uvicorn app.main:app --reload
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine.catalog import delete_product, save_product
from engine.model import Rule, list_scenarios, load_scenario
from engine.repair import evaluate, repair_all, repair_step, serial_state

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="AssemblySync")


class RunBody(BaseModel):
    scenario: str
    rules: list[dict] = []


class RepairBody(RunBody):
    mode: str = "step"  # "step" | "all"


def _scenario(name: str):
    try:
        return load_scenario(name)
    except KeyError:
        raise HTTPException(404, f"unknown scenario '{name}'")


@app.get("/api/scenarios")
def scenarios():
    out = []
    for name in list_scenarios():
        s = load_scenario(name)
        d = s.to_dict()
        out.append({"name": name, "title": s.title, "parts": len(s.parts),
                    "machines": len(s.machines), "custom": d["custom"], "edited": d["edited"]})
    return out


@app.get("/api/scenarios/{name}")
def scenario(name: str):
    return _scenario(name).to_dict()


@app.post("/api/scenarios")
def save(body: dict):
    try:
        name = save_product(body)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"name": name}


@app.put("/api/scenarios/{name}")
def update(name: str, body: dict):
    try:
        save_product(body, name=name)
    except KeyError:
        raise HTTPException(404, f"unknown scenario '{name}'")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"name": name}


@app.delete("/api/scenarios/{name}")
def delete(name: str):
    try:
        result = delete_product(name)
    except KeyError:
        raise HTTPException(404, f"unknown scenario '{name}'")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"name": name, "result": result}


@app.post("/api/run")
def run(body: RunBody):
    scn = _scenario(body.scenario)
    rules = [Rule.from_dict(r) for r in body.rules]
    st = evaluate(scn, rules) or serial_state(scn, rules)
    return st.to_dict()


@app.post("/api/repair")
def repair(body: RepairBody):
    scn = _scenario(body.scenario)
    rules = [Rule.from_dict(r) for r in body.rules]
    st = repair_all(scn, rules) if body.mode == "all" else repair_step(scn, rules)
    return st.to_dict()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

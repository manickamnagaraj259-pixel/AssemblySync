AssemblySync
A deadlock-aware scheduling engine and interactive web visualizer for multi-part product assembly.

Standard schedulers plan as if parts can wait in unlimited buffers between stations. On a real shop floor with no intermediate waiting space (each station holds at most one part at a time), an optimistic schedule can deadlock—two or more parts sit finished on stations, each waiting for the station held by another.

AssemblySync demonstrates the full loop end to end:

Solve (engine/solver.py) — An OR-Tools CP-SAT model schedules operations to minimize station idle time and makespan assuming unlimited buffering.
Simulate (engine/simulator.py) — An event-driven blocking simulator runs that schedule under strict floor rules (capacity-1 stations, no buffers, no simultaneous swaps). Finished parts block their current station until their next station is free.
Detect (engine/detector.py) — When a run freezes, a NetworkX wait-for graph identifies the circular wait (held and after edges).
Repair (engine/repair.py) — A repair loop converts cycle edges into explicit precedence rules ("P1 step 1 goes before P2 step 0 on M2"), re-solves, and picks the candidate that minimizes simulated floor idle (with a serial fallback if needed).
Project Structure

├── app/
│   └── main.py              # FastAPI backend & static file server
├── engine/
│   ├── model.py             # Scenario, Rule, Lock, Plan data models & loader
│   ├── solver.py            # OR-Tools CP-SAT scheduler
│   ├── simulator.py         # Event-driven zero-buffer blocking floor simulator
│   ├── detector.py          # Wait-for graph & cycle detection (NetworkX)
│   ├── repair.py            # Iterative rule-adding repair loop & serial fallback
│   └── catalog.py           # Validation and CRUD for custom/edited scenarios
├── scenarios/
│   ├── main.json            # Built-in 15-part, 3-station gearbox scenario
│   ├── toy.json             # Built-in 2-part, 2-station minimal deadlock demo
│   └── user/                # Custom & edited user scenarios
├── static/
│   ├── index.html           # Single-page UI (Gantt, wait-for graph, rules, editor)
│   ├── app.js               # Frontend state, API calls, SVG Gantt & graph rendering
│   ├── editor.js            # Product/scenario modal editor
│   └── styles.css           # Stylesheet
├── tests/
│   ├── test_api.py          # API endpoint tests
│   ├── test_engine.py       # Solver, simulator, detector, and repair unit tests
│   ├── test_main_scenario.py# Gearbox scenario demo guarantees
│   └── test_products.py     # Product catalog & validation tests
└── tools/
    └── make_scenario.py     # Seeded generator for 15-part deadlock scenarios
Getting Started

Prerequisites

Python 3.11–3.13 (note: ortools 9.15 provides prebuilt wheels up to Python 3.13)
Installation

python -m venv .venv
.\.venv\Scripts\activate
pip install ortools fastapi uvicorn networkx pytest httpx
(Note: On Windows with Application Control enabled, if pandas==3.1.2 fails to load a .pyd extension when imported by ortools, install pandas==2.2.3.)

Run the Web App

.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
Then open http://127.0.0.1:8765 in your browser.

Run Tests

.\.venv\Scripts\python.exe -m pytest -v
Generate Scenarios

.\.venv\Scripts\python.exe -m tools.make_scenario [first_seed] [tries]
Features & API

Web UI

Scenario Switcher & Product Editor: Switch between built-in (main, toy) and custom scenarios, or create/edit/delete products with custom stations, part routes, and assembly times.
Run & Repair Controls: Run the initial CP-SAT schedule, step through repairs one rule at a time (Repair one step), or run the full repair loop (Repair until it runs).
Interactive Views: Toggle between Floor run, Solver plan, and Before repair Gantt timelines, inspect the Who waits for whom wait-for graph, and review the generated precedence rules.
HTTP API (app/main.py)

GET / — Serves the web UI (static/index.html)
GET /api/scenarios — List all built-in and custom scenarios
GET /api/scenarios/{name} — Fetch a single scenario definition
POST /api/scenarios — Create a new custom scenario
PUT /api/scenarios/{name} — Update an existing scenario
DELETE /api/scenarios/{name} — Delete a custom scenario (or revert an edited built-in)
POST /api/run — Solve and simulate a scenario with { "scenario": "...", "rules": [...] }
POST /api/repair — Run one repair step or repair to completion with { "scenario": "...", "rules": [...], "mode": "step" | "all" }

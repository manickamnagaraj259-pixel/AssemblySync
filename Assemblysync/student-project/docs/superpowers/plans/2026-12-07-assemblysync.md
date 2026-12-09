# AssemblySync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A web app that plans 15 parts on 3 capacity-1 machines for minimum station idle, shows the plan deadlocking on the floor, and repairs it into a plan that really runs.

**Architecture:** Python engine (CP-SAT solver → event-driven blocking simulator → wait-for-graph detector → rule-adding repair loop), FastAPI JSON API, one static page (HTML/CSS/vanilla JS, SVG Gantt + graph). Stateless API: the client sends the current rule list.

**Tech Stack:** Python 3.11 venv (`.venv`), ortools 9.15, fastapi, uvicorn, networkx, pytest, httpx.

**Spec:** `docs/superpowers/specs/2026-12-07-assemblysync-design.md`

## Global Constraints
- Machine holds exactly 1 part total; finished part blocks its machine until its next machine is empty; no simultaneous swaps; raw stock and assembly staging unlimited.
- Idle per machine = (time machine is released by its last part − its first start) − processing on it. Simulated idle is the score; frozen = ∞.
- Solver: `num_workers=1`, `random_seed=0`, `max_deterministic_time` limit (deterministic).
- Operations named "part + step", e.g. `P3 step 2 (M1)`.
- Not a git repo: no commit steps.

## Review Focus
1. Machine revisited by the same part on consecutive steps — simulator must allow the part to continue on the machine it holds (test in Task 2).
2. Repair candidate that contradicts an earlier rule → solver infeasible → candidate skipped, not crash (test in Task 4).
3. Every candidate fails / iteration cap → serial fallback completes and is flagged (test in Task 4).
4. Unknown scenario name → API 404, not 500 (test in Task 5).
5. Simulator honours planned start times as earliest starts, so "waiting for time" is never reported as a freeze (test in Task 2).

---

### Task 1: Model + solver
**Files:** create `engine/__init__.py`, `engine/model.py`, `engine/solver.py`, `scenarios/toy.json`, `tests/test_solver.py`
**Produces:**
- `OpRef = tuple[str, int]` (part id, step index from 0)
- `Scenario(name, machines: list[str], parts: dict[str, list[dict[str,int]]], assembly_parts: list[str], assembly_time: int)`; `load_scenario(name) -> Scenario` reading `scenarios/<name>.json`; raises `KeyError` if missing.
- `Rule(first: OpRef, second: OpRef, machine: str)` with `.text()` → `"P1 step 1 goes before P2 step 0 on M2"`.
- `Plan(assign: dict[OpRef,str], start: dict[OpRef,int], end: dict[OpRef,int], order: dict[str, list[OpRef]], makespan: int, idle: int)`
- `solve(scn, rules, limit=2.0) -> Plan | None` (None if infeasible)
- [ ] Test `test_toy_solver`: makespan 7, idle 0 (solver may shift P2's M2 start; promised idle is 0), order M1 = [P1.0, P2.1], M2 = [P2.0, P1.1].
- [ ] Test `test_rule_infeasible`: rules P1.1<P2.0 on M2 and P2.0<P1.1 on M2 → `None`.
- [ ] Implement; objective `W*idle + makespan`, `W = horizon+1`.

### Task 2: Simulator
**Files:** create `engine/simulator.py`, `tests/test_simulator.py`
**Produces:** `Segment(part, step, machine, start, end, kind: "process"|"blocked")`; `SimResult(completed, segments, freeze_time, holds: dict[str,OpRef|None], waiting: dict[str,str], ops_done, makespan, idle_by_machine, total_idle)` (`total_idle=inf` when frozen); `simulate(scn, plan) -> SimResult`.
- [ ] `test_toy_freezes`: completed False, freeze_time 3, holds M1=P1.0, M2=P2.0.
- [ ] `test_repaired_toy`: plan solved with rule P1.1<P2.0 on M2 → completed, makespan 11, idle {M1:4, M2:0}.
- [ ] `test_revisit_same_machine`: part with route M1→M1 completes.
- [ ] `test_waits_for_planned_start`: op planned at t=5 on empty machine starts at 5, run completes.
- [ ] Implement event loop: at time t, repeat until no change — for each empty machine take next op in its order; start it if the part's next step matches, the part is free (raw stock or finished & blocked, or holding this very machine) and t ≥ planned start. Moving frees the old machine. Last step → staging. Advance t to next processing end or planned start; none left and not done → frozen.

### Task 3: Detector
**Files:** create `engine/detector.py`, `tests/test_detector.py`
**Produces:** `Edge(waiter: str, holder: str, machine: str, kind: "held"|"after", waiter_op: OpRef, holder_op: OpRef)`; `find_cycle(scn, plan, sim) -> list[Edge] | None`; raises `RuntimeError` if frozen but no cycle.
- [ ] `test_toy_cycle`: two "held" edges P1→P2 (M2), P2→P1 (M1).
- [ ] Implement with networkx `find_cycle` on part graph.

### Task 4: Repair
**Files:** create `engine/repair.py`, `tests/test_repair.py`
**Produces:** `State(plan, sim, cycle, rules, fallback: bool)`; `evaluate(scn, rules) -> State`; `repair_step(scn, rules) -> State`; `repair_all(scn, rules, cap=20) -> State`; `serial_state(scn) -> State`.
- Candidate per edge: `Rule(edge.waiter_op, edge.holder_op, edge.machine)`. Score tuple: completed first; then lowest idle, makespan; frozen: more ops_done, later freeze; tie → cycle order.
- [ ] `test_toy_repair_picks_idle_4`: one step → rule P1.1<P2.0 on M2, idle 4, makespan 11.
- [ ] `test_infeasible_candidate_skipped`, `test_fallback_flagged` (cap=0 on frozen scenario → fallback True, completed).

### Task 5: Main scenario + API
**Files:** create `scenarios/main.json`, `tools/make_scenario.py`, `app/main.py`, `tests/test_main_scenario.py`, `tests/test_api.py`
- main.json: 15 parts, M1–M3, 2–4 steps, crossing routes; generated by seeded script, kept only if: first sim freezes with all-"held" cycle and `repair_all` completes in ≤5 steps.
- API: `GET /api/scenarios`, `GET /api/scenarios/{name}`, `POST /api/run {scenario}`, `POST /api/repair {scenario, rules, mode}`; state JSON per §6 of spec; unknown scenario → 404; serves `static/` at `/`.
- [ ] Tests for scenario properties, API 200 paths and 404.

### Task 6: Page
**Files:** create `static/index.html`, `static/styles.css`, `static/app.js`
- Input table, metrics, executed Gantt (process / blocked / freeze line), wait-for graph (red cycle), repaired Gantt, rules list, buttons Run / Repair one step / Repair all, scenario switch.
- Then `unslop` pass; verify in the browser pane.

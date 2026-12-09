# AssemblySync — Design

*A deadlock-aware scheduling engine for multi-part product assembly.*
Date: 2026-12-07 · Status: draft for approval

## 1. Intent and why

A product needs 15 parts. Each part goes through 2–4 machining operations on
3 shared machines, then all parts meet at one final assembly. The 3 machines
are stations run by robotic arms or human operators. **The main objective is
minimum idle time of these 3 stations.** A station is idle whenever, between
its first and last job, it is not processing: either empty (waiting for a
part) or holding a finished part it cannot pass on (blocked).

A normal scheduler plans assuming parts can always wait somewhere between
machines, so its plans look tight. On a real floor with no room to wait, that
plan can freeze: two parts each sit on the machine the other needs
(deadlock) — and a deadlock is idle time that never ends.

AssemblySync shows, end to end:

1. a solver produces a plan (assuming unlimited waiting space),
2. a simulator runs that plan under the real "no waiting space" rule and
   shows it freezes,
3. a detector draws the circular wait as a red cycle,
4. a repair loop adds one ordering rule per cycle, re-solves, and repeats
   until the plan actually runs to completion.

Pitch: *"The solver promised 1 minute of station idle time. On the floor,
that plan freezes and the stations sit idle forever. My system finds a plan
that really runs, with 4 minutes of idle."* (toy example, §4.1)

Context: overnight hackathon build, judged on a ~3-minute live demo plus
technical questions from judges who may know scheduling.

## 2. Goals, non-goals, anti-goals

**Goals**
- Minimize total idle time of the 3 stations, measured on the plan as it
  actually runs (simulated), not as the solver promised.
- A deadlock that is real, reproducible, and explainable from the rules —
  not luck or a hard-coded animation.
- Repair that provably ends in a plan the simulator completes.
- One-screen demo: input → frozen plan + red cycle → Repair → working plan.
- Every repair step explainable as a sentence ("P2 may not enter M2 before P1
  has passed through it").

**Non-goals**
- Real factory data, MES/ERP integration.
- Petri-net or Banker's-algorithm formulation (mentioned as future work).
- Globally optimal deadlock-free schedules.
- Multiple products, machine breakdowns, rush orders.
- Polished product UI (Streamlit look is fine).

**Anti-goals (failure even if it "works")**
- The "deadlock" only exists because of a bug or a scripted demo path.
- The UI says "deadlock-free" while the simulator would still freeze.
- Repair that just delays starts and happens to dodge the cycle by timing.
- Hours spent on UI before the engine passes the toy test.

## 3. Constraints

- Overnight build; Windows 11 machine.
- Installed Python is 3.8.5 — too old. Install Python 3.11 or 3.12 and use a
  venv in the project folder.
- Libraries: `ortools` (CP-SAT), `streamlit`, `plotly` (Gantt),
  `networkx` (graph + cycle finding), `pytest`.
- Integer time units (minutes).

## 4. The model

### 4.1 Floor rule (decided: option "a")
- Each machine holds **exactly one part in total** — no separate waiting slot.
- A part that finishes an operation **stays on that machine (blocking it)**
  until its next machine is free; at that instant it moves and frees the old
  machine. Moves are instantaneous.
- Two parts cannot swap machines at the same instant.
- A part's first operation needs no upstream machine (parts start from raw
  stock, unlimited).
- After its last operation a part moves to the **assembly staging area,
  which has unlimited space**. Assembly starts when all required parts are
  there.

Toy case (must be reproduced exactly as a test):

| Part | Route | Times |
|---|---|---|
| P1 | M1 → M2 | 3, 2 |
| P2 | M2 → M1 | 2, 4 |

Solver plan (unlimited waiting): makespan 7, station idle 1 (M2 empty 2–3).
Simulation: at t=3 P1 holds M1 waiting for M2, P2 holds M2 waiting for M1 →
deadlock (idle unbounded). Two repair candidates, both makespan 11:

| Rule added | M1 idle | M2 idle | Total idle |
|---|---|---|---|
| P1 before P2 on M2 | 4 (empty 3–7) | 0 | **4** ← chosen |
| P2 before P1 on M1 | 0 | 7 (empty 2–9) | 7 |

The test requires the first rule, total idle 4, makespan 11.

(Assembly is omitted in the toy, or given assembly time 0.)

### 4.2 Input data (JSON scenario file)
- `machines`: list of IDs (M1–M3; schema allows 4).
- `parts`: 15 parts; each has an ordered list of operations (a route may
  revisit a machine; everything — rules, detector, UI — refers to an
  operation as "part + step number", e.g. "P3 step 2 (M1)"); each operation
  has `{machine_id: processing_time}` for its eligible machines (usually one;
  schema allows several — solver picks).
- `assembly`: `{required_parts: [...], time: N}` (all 15 in the main
  scenario).
- Two scenario files ship: `toy.json` (2 parts) and `main.json` (15 parts).
- `main.json` is hand-designed with crossing routes so that the solver's
  first plan **does deadlock** in simulation, and repair succeeds within
  roughly 1–5 iterations. The builder tunes it until this holds and pins it
  with a test.
- *Builder-check call:* the first deadlock in `main.json` must be
  **physical** — its cycle made only of "held by" edges (§5.3), never of
  "must go after" edges, so no judge can call it an artifact of rigid plan
  order.

## 5. Architecture (approach A)

```
scenario.json ─▶ Solver (CP-SAT, unlimited waiting)
                     │ plan: machine assignment + per-machine order + times
                     ▼
                 Simulator (rule 4.1, follows the plan's per-machine order)
                     │ completes? ──yes──▶ done (actual makespan)
                     │ no: frozen state
                     ▼
                 Detector (wait-for graph → cycle)
                     ▼
                 Repair: cycle → one ordering rule → add to solver → re-solve
                     └──────────── loop ───────────┘
```

### 5.1 Solver
- OR-Tools CP-SAT, interval variables, optional intervals for machine
  choice, `AddNoOverlap` per machine, precedence within each part, assembly
  starts after all required parts end.
- **Objective: minimize total station idle time**, defined per machine as
  (last end − first start − total processing on it), summed over the 3
  machines. In CP-SAT: per machine a first-start variable (min over its
  operations' starts) and last-end variable (max over ends); processing
  total is a constant for single-eligible ops and a sum of chosen durations
  for flexible ones. Secondary (tie-break, small weight): makespan, so the
  solver does not stretch the plan for no gain.
- Why per-machine windows: measuring idle over the common window [0,
  makespan] would make total idle = 3 × makespan − constant, i.e. identical
  to minimizing makespan. Per-machine windows reward keeping each station
  continuously busy once it starts, which is what "minimum idle of the arm
  or operator" means.
- In the solver's world (unlimited waiting) blocked time cannot exist, so
  the solver only sees empty gaps. **The real idle number comes from the
  simulator**, which also counts blocked time. Every score shown or compared
  uses the simulated idle.
- Inventory time (finished parts waiting in staging) is reported only.
- Accepts a list of extra ordering rules: "op X precedes op Y on machine M"
  (`end(X) <= start(Y)`, both forced onto M if flexible).
- Time limit per solve: a few seconds; take best found solution.
- *Builder-check call:* solve deterministically (1 search worker, fixed
  seed) so runs and tests are reproducible. The demo solves live; the app
  also saves each completed run to disk so a precomputed replay is available
  as a backup if live solving is too slow on stage.

### 5.2 Simulator
- Input: the plan's machine assignment and **per-machine processing order**
  (not the planned times). Execution is order-driven and as-soon-as-possible:
  an operation starts when (its machine is empty) and (it is next in that
  machine's order) and (its part is available: at start for op 1, or finished
  its previous op and the move is possible).
- Event-driven; records for every part per machine: processing interval and
  **blocked interval** (finished but waiting to move).
- Ends either *completed* (actual makespan, incl. assembly) or *frozen*
  (time of freeze + full state: who holds what, who waits for what).

### 5.3 Detector
- Wait-for graph at the freeze: nodes are parts; edge Pi → Pj labelled with
  machine M when Pi needs M and either
  - Pj currently holds M ("held by"), or
  - M is empty but Pj is ahead of Pi in M's order and hasn't arrived
    ("must go after").
- Find a cycle (networkx `find_cycle` / DFS). Report it as part/machine
  chain for display.
- Note: a frozen state always contains a cycle under these rules; if the
  detector finds none, that is a bug — fail loudly.

### 5.4 Repair

> **As built (2026-12-08), replaces the ordering-rule loop below.** On the
> 15-part case, one ordering rule per cycle never converged (40+ rounds:
> the solver reshuffles and new cycles appear). Repair now uses **lock**
> rules: "Pn has nowhere to wait — it keeps its station until the next one
> is free". A locked part is planned under the real floor rule (holds its
> machine until its next step starts, +1 min unload so no same-instant
> swaps). *Repair one step* tries locking each part in the cycle and keeps
> the best; *Repair until it runs* locks every part in one solve (the exact
> floor model, which cannot deadlock), ~4 s on the main scenario. Serial
> fallback kept. Toy result unchanged: idle 4, makespan 11. Main scenario
> (seed 2): promised idle 0 → frozen at minute 6 (P15↔P7) → idle 42,
> makespan 91.

*Original design:*
- For each edge Pi →(M) Pj in the cycle, the candidate rule is "Pi's op on M
  goes before Pj's op on M" (reverse who gets M first).
- Try each candidate: add to the rule set, re-solve, simulate. Keep the
  candidate that gives the best outcome. *Builder-check call — ranking:*
  completed runs beat frozen ones; among completed, lowest simulated
  station idle, then makespan; among frozen, more operations finished, then later
  freeze time. Remaining ties: first candidate in cycle order.
  Skip candidates that make the solver infeasible (contradictory rules).
- Repeat until the simulation completes, up to an iteration cap (e.g. 20).
- **Guaranteed fallback:** if the cap is hit or every candidate fails, admit
  parts one at a time (serial schedule) — always completes. The UI says the
  fallback was used.
- Every added rule is shown in plain words.

## 6. Screen (web app, single page)

*Changed 2026-12-07 at the user's request:* the front end is a custom web
page instead of Streamlit, so it can be designed to look made-by-a-person
rather than generated. Stack: FastAPI serves a JSON API and one static
page (HTML + CSS + vanilla JS, Gantt and graph drawn as SVG, no build
step). The UI gets a design pass with the `unslop` skill.

API: `GET /api/scenarios`, `GET /api/scenarios/{name}`,
`POST /api/run {scenario}` → plan + simulated run + cycle,
`POST /api/repair {scenario, rules, mode: step|all}` → new state.

Layout:

```
[Scenario: toy | main]   [Run scheduling]  [Repair one step] [Repair all]

Input: parts table (part, route, times) · machines · rule "1 part per machine"

Metrics: Station idle — solver promised: 1 | on floor: FROZEN at t=3 (∞)
         | repaired: 4      Makespan: 7 → frozen → 11
         Idle per station: M1 4 · M2 0 · M3 –   Repair steps: 1
         Inventory time: …

┌ Gantt: plan as executed ─────────┐  ┌ Wait-for graph ─────────┐
│ bars: processing (colour/part),  │  │ parts as nodes, cycle   │
│ blocked time hatched/grey,       │  │ edges red, labelled by  │
│ red line at freeze time          │  │ machine                 │
└──────────────────────────────────┘  └─────────────────────────┘
┌ Gantt: repaired plan as executed ┐  Rules added:
│                                  │  1. P1 goes before P2 on M2
└──────────────────────────────────┘
```

- Gantts show the **simulated** run, not the solver's times, so "frozen" is
  visible as bars that stop and blocked segments that never end.
- Optionally overlay or tab the solver's promised plan for contrast.
- Input table is read-only (editing is a stretch goal).

## 7. Testing

- Toy: solver makespan 7, solver idle 1; simulator freezes at t=3;
  detector cycle {P1, P2}; one repair adds "P1 before P2 on M2" →
  simulated idle 4, makespan 11, completes.
- Idle accounting: blocked time counts as idle; a unit test with a forced
  block checks it.
- Main scenario: first plan freezes; repair loop completes; final simulated
  run has no overlap on any machine and respects all routes.
- Fallback path completes on any scenario.

## 8. Approaches considered

- **A. Python engine + Streamlit.** Fastest route to Gantts and the cycle
  graph, but looks like a generic data app.
- **B. Same engine + custom FastAPI/HTML front end (chosen, revised).**
  First picked A; the user then asked for a web app designed to not look
  AI-generated, which Streamlit cannot deliver.
- **C. Model the floor rule inside the solver.** First plan already
  deadlock-free, so there's no cycle to show and the story disappears. Kept
  only as possible later comparison.
- Repair: **add an ordering rule and re-solve (chosen)** over "delay a start
  by one unit", because a delay does not break a crossing (toy example) and
  each rule is explainable.

## 9. Left to the builder
- File/module layout, exact JSON field names, Gantt and graph styling.
- Solver weights and time limits.
- Designing `main.json` (within §4.2 requirements).
- Whether to build the optional "independent vs synchronized" inventory
  comparison (stretch, after everything above works).

## 10. Honesty slide (for the pitch)
- Data is simulated.
- Repair finds a working plan, not the best possible one.
- The wait-for-graph check is a simpler stand-in for the Petri-net models in
  the research; the pipeline (plan → simulate → detect → repair) is the point.

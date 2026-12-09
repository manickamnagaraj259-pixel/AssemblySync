"""CP-SAT planner. Assumes unlimited waiting space between machines (the
optimistic world); the simulator later checks the plan against the real
one-part-per-machine rule.

Objective (lexicographic via weights): minimise total station idle time,
where a station's idle = (last end - first start) - processing on it; then
makespan as a tie-break.
"""
from __future__ import annotations

from ortools.sat.python import cp_model

from .model import Lock, OpRef, Plan, Rule, Scenario


def solve(scn: Scenario, rules: list, limit: float = 2.0) -> Plan | None:
    m = cp_model.CpModel()
    ops = scn.ops()
    horizon = 2 * sum(max(scn.options(op).values()) for op in ops) + scn.assembly_time
    locked = {r.part for r in rules if isinstance(r, Lock)}
    rules = [r for r in rules if isinstance(r, Rule)]

    start = {op: m.NewIntVar(0, horizon, f"s{op}") for op in ops}
    end = {op: m.NewIntVar(0, horizon, f"e{op}") for op in ops}
    present = {}
    per_machine: dict[str, list] = {mc: [] for mc in scn.machines}
    proc_terms: dict[str, list] = {mc: [] for mc in scn.machines}

    for op in ops:
        part, step = op
        opts = scn.options(op)
        s, e = start[op], end[op]
        # When does the op give its machine back? Normally at its end; a
        # locked part keeps the machine until it starts its next step.
        if part in locked and step < scn.last_step(part):
            release = start[part, step + 1]
            # 1 minute to unload after the part moves on: two parts can
            # never swap machines at the same instant (nowhere to put one).
            occ_end = m.NewIntVar(0, horizon + 1, f"o{op}")
            m.Add(occ_end == release + 1)
        else:
            release = occ_end = e
        lits = []
        for mc, dur in opts.items():
            lit = m.NewBoolVar(f"x{op}{mc}")
            m.Add(e == s + dur).OnlyEnforceIf(lit)
            hold = m.NewIntVar(0, horizon + 1, f"h{op}{mc}")
            iv = m.NewOptionalIntervalVar(s, hold, occ_end, lit, f"i{op}{mc}")
            per_machine[mc].append((op, iv, lit, s, release))
            proc_terms[mc].append(dur * lit)
            present[op, mc] = lit
            lits.append(lit)
        m.AddExactlyOne(lits)

    # route precedence inside each part
    for part, steps in scn.parts.items():
        for k in range(len(steps) - 1):
            m.Add(end[part, k] <= start[part, k + 1])

    # machine capacity (occupation = start .. release)
    for mc in scn.machines:
        m.AddNoOverlap([iv for _, iv, _, _, _ in per_machine[mc]])

    # extra ordering rules from the repair loop
    for r in rules:
        if r.machine not in scn.options(r.first) or r.machine not in scn.options(r.second):
            return None
        m.Add(present[r.first, r.machine] == 1)
        m.Add(present[r.second, r.machine] == 1)
        m.Add(end[r.first] <= start[r.second])

    # assembly
    asm_start = m.NewIntVar(0, horizon, "asm")
    for part in scn.assembly_parts:
        m.Add(asm_start >= end[part, scn.last_step(part)])
    makespan = m.NewIntVar(0, horizon, "makespan")
    m.Add(makespan == asm_start + scn.assembly_time)

    # idle per machine
    idle_vars = {}
    for mc in scn.machines:
        first = m.NewIntVar(0, horizon, f"first{mc}")
        last = m.NewIntVar(0, horizon, f"last{mc}")
        m.Add(last >= first)
        for _, _, lit, s, rel in per_machine[mc]:
            m.Add(first <= s).OnlyEnforceIf(lit)
            m.Add(last >= rel).OnlyEnforceIf(lit)
        idle = m.NewIntVar(0, horizon, f"idle{mc}")
        m.Add(idle == last - first - sum(proc_terms[mc]))
        idle_vars[mc] = idle

    total_idle = sum(idle_vars.values())
    m.Minimize(total_idle * (horizon + 1) + makespan)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = limit
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None

    assign: dict[OpRef, str] = {}
    for (op, mc), lit in present.items():
        if solver.Value(lit):
            assign[op] = mc
    st = {op: solver.Value(start[op]) for op in ops}
    en = {op: solver.Value(end[op]) for op in ops}
    order = {
        mc: sorted((op for op in ops if assign[op] == mc), key=lambda o: (st[o], o))
        for mc in scn.machines
    }
    by_mc = {mc: solver.Value(v) for mc, v in idle_vars.items()}
    return Plan(
        assign=assign,
        start=st,
        end=en,
        order=order,
        makespan=solver.Value(makespan),
        idle=sum(by_mc.values()),
        assembly_start=solver.Value(asm_start),
        idle_by_machine=by_mc,
    )

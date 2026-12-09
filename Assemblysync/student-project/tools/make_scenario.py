"""Search seeded random 15-part scenarios for one that makes a good demo:
the solver's first plan freezes on the floor with a purely physical cycle
("held" edges only), and the repair loop fixes it in 1-5 steps without the
serial fallback. Writes the winner to scenarios/main.json.

Usage: python -m tools.make_scenario [first_seed] [tries]
"""
from __future__ import annotations

import json
import random
import sys
import time

from engine.model import SCENARIO_DIR, scenario_from_dict
from engine.repair import evaluate, repair_all

MACHINES = ["M1", "M2", "M3"]


FORWARD = [["M1", "M2", "M3"], ["M1", "M2"], ["M2", "M3"], ["M1", "M3"]]
CROSSING = [["M3", "M1"], ["M2", "M1"], ["M3", "M2", "M1"], ["M1", "M3", "M2"],
            ["M2", "M3", "M1", "M2"], ["M3", "M1", "M2"]]


def generate(seed: int, n_cross: int = 3) -> dict:
    """Mostly a flow line (M1 -> M2 -> M3, which can never deadlock on its
    own) plus a few parts whose routes run against it."""
    rng = random.Random(seed)
    cross_ids = set(rng.sample(range(1, 16), n_cross))
    parts = []
    for i in range(1, 16):
        route = rng.choice(CROSSING if i in cross_ids else FORWARD)
        parts.append({"id": f"P{i}", "steps": [{m: rng.randint(2, 8)} for m in route]})
    return {
        "title": "Gearbox: 15 parts, 3 stations",
        "machines": MACHINES,
        "parts": parts,
        "assembly": {"parts": [p["id"] for p in parts], "time": 10},
    }


def check(data: dict) -> dict | None:
    scn = scenario_from_dict(data, "main")
    t0 = time.time()
    st = evaluate(scn, [])
    if st is None or st.sim.completed:
        return None
    if any(e.kind != "held" for e in st.cycle) or len(st.cycle) > 3:
        return None
    first = st
    st = repair_all(scn, [])
    if st.fallback or not st.sim.completed:
        return None
    steps = len(st.rules)
    return {
        "promised_idle": first.plan.idle,
        "freeze": first.sim.freeze_time,
        "cycle": [(e.waiter, e.machine, e.holder) for e in first.cycle],
        "steps": steps,
        "idle": st.sim.total_idle,
        "makespan": st.sim.makespan,
        "seconds": round(time.time() - t0, 1),
    }


def main() -> None:
    seed0 = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    tries = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    for seed in range(seed0, seed0 + tries):
        data = generate(seed)
        res = check(data)
        print(seed, res, flush=True)
        if res:
            data["seed"] = seed
            (SCENARIO_DIR / "main.json").write_text(json.dumps(data, indent=2))
            print("wrote scenarios/main.json")
            return


if __name__ == "__main__":
    main()

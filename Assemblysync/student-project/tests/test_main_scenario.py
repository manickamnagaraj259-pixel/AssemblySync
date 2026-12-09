from engine.model import load_scenario
from engine.repair import evaluate, repair_all


def test_main_scenario_demo_properties():
    scn = load_scenario("main")
    assert len(scn.parts) == 15 and scn.machines == ["M1", "M2", "M3"]
    first = evaluate(scn, [])
    assert not first.sim.completed
    assert first.cycle and all(e.kind == "held" for e in first.cycle)
    done = repair_all(scn, [])
    assert done.sim.completed and not done.fallback
    # every machine runs one part at a time in the final floor run
    for mc in scn.machines:
        segs = sorted((s for s in done.sim.segments if s.machine == mc), key=lambda s: s.start)
        for a, b in zip(segs, segs[1:]):
            assert a.end <= b.start

"""Runs a plan on the real floor: one part per machine, a finished part keeps
its machine (blocks it) until its next machine is empty, no simultaneous
swaps. Machines follow the plan's per-machine order; an operation never
starts before its planned start time.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .model import OpRef, Plan, Scenario


@dataclass
class Segment:
    part: str
    step: int
    machine: str
    start: int
    end: int
    kind: str  # "process" | "blocked"
    open: bool = False  # still running when the floor froze

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class SimResult:
    completed: bool
    segments: list[Segment]
    freeze_time: int | None
    holds: dict[str, OpRef | None]
    waiting: dict[str, str]  # part -> machine it needs next
    ops_done: int
    makespan: int | None
    idle_by_machine: dict[str, float]
    total_idle: float
    assembly_start: int | None = None
    next_step: dict[str, int] = field(default_factory=dict)
    arrivals: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        def num(x):
            return None if x is None or (isinstance(x, float) and math.isinf(x)) else x

        return {
            "completed": self.completed,
            "segments": [s.to_dict() for s in self.segments],
            "freeze_time": self.freeze_time,
            "holds": {
                mc: ({"part": op[0], "step": op[1]} if op else None)
                for mc, op in self.holds.items()
            },
            "waiting": self.waiting,
            "ops_done": self.ops_done,
            "makespan": self.makespan,
            "idle_by_machine": {mc: num(v) for mc, v in self.idle_by_machine.items()},
            "total_idle": num(self.total_idle),
            "assembly_start": self.assembly_start,
            "arrivals": self.arrivals,
        }


def simulate(scn: Scenario, plan: Plan) -> SimResult:
    parts = list(scn.parts)
    nxt = {p: 0 for p in parts}  # next step to start
    loc: dict[str, str | None] = {p: None for p in parts}  # machine held
    busy_until: dict[str, int | None] = {p: None for p in parts}
    occ: dict[str, OpRef | None] = {mc: None for mc in scn.machines}
    ptr = {mc: 0 for mc in scn.machines}
    first_start: dict[str, int] = {}
    last_release: dict[str, int] = {}
    processing = {mc: 0 for mc in scn.machines}
    segments: list[Segment] = []
    open_blocked: dict[str, Segment] = {}  # part -> blocked segment
    arrivals: dict[str, int] = {}

    def release(mc: str, t: int) -> None:
        occ[mc] = None
        last_release[mc] = t

    t = 0
    while True:
        # 1. finish processing at time t
        for p in parts:
            if busy_until[p] == t:
                busy_until[p] = None
                op = (p, nxt[p])
                mc = loc[p]
                nxt[p] += 1
                if nxt[p] == len(scn.parts[p]):  # leaves for assembly staging
                    release(mc, t)
                    loc[p] = None
                    arrivals[p] = t
                else:
                    seg = Segment(p, op[1], mc, t, t, "blocked")
                    open_blocked[p] = seg

        # 2. start everything that can start now (fixed point)
        changed = True
        while changed:
            changed = False
            for mc in scn.machines:
                order = plan.order[mc]
                if ptr[mc] >= len(order):
                    continue
                p, s = order[ptr[mc]]
                holder = occ[mc]
                if holder is not None and holder[0] != p:
                    continue
                if nxt[p] != s or busy_until[p] is not None:
                    continue
                if t < plan.start[(p, s)]:
                    continue
                # move part p from wherever it is
                if p in open_blocked:
                    seg = open_blocked.pop(p)
                    seg.end = t
                    if seg.end > seg.start:
                        segments.append(seg)
                if loc[p] is not None and loc[p] != mc:
                    release(loc[p], t)
                dur = scn.options((p, s))[mc]
                occ[mc] = (p, s)
                loc[p] = mc
                busy_until[p] = t + dur
                first_start.setdefault(mc, t)
                processing[mc] += dur
                segments.append(Segment(p, s, mc, t, t + dur, "process"))
                ptr[mc] += 1
                changed = True

        if len(arrivals) == len(parts):
            break

        # 3. advance time to the next event
        events = [b for b in busy_until.values() if b is not None]
        for mc in scn.machines:
            if ptr[mc] < len(plan.order[mc]):
                ps = plan.start[plan.order[mc][ptr[mc]]]
                if ps > t:
                    events.append(ps)
        if not events:
            # frozen: nothing is processing and nothing can ever start
            for seg in open_blocked.values():
                seg.end = t
                seg.open = True
                segments.append(seg)
            waiting = {}
            for p in parts:
                if nxt[p] < len(scn.parts[p]):
                    waiting[p] = plan.assign[(p, nxt[p])]
            return SimResult(
                completed=False,
                segments=sorted(segments, key=lambda g: (g.start, g.machine)),
                freeze_time=t,
                holds=dict(occ),
                waiting=waiting,
                ops_done=sum(nxt.values()),
                makespan=None,
                idle_by_machine={mc: math.inf for mc in scn.machines},
                total_idle=math.inf,
                arrivals=arrivals,
                next_step=dict(nxt),
            )
        t = min(events)

    asm_start = max((arrivals[p] for p in scn.assembly_parts), default=0)
    idle = {
        mc: (last_release[mc] - first_start[mc] - processing[mc]) if mc in first_start else 0
        for mc in scn.machines
    }
    return SimResult(
        completed=True,
        segments=sorted(segments, key=lambda g: (g.start, g.machine)),
        freeze_time=None,
        holds={mc: None for mc in scn.machines},
        waiting={},
        ops_done=sum(nxt.values()),
        makespan=asm_start + scn.assembly_time,
        idle_by_machine=idle,
        total_idle=sum(idle.values()),
        assembly_start=asm_start,
        arrivals=arrivals,
    )

"""Wait-for graph at the moment the floor froze, and the circular wait in it."""
from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from .model import OpRef, Plan, Scenario, op_label
from .simulator import SimResult


@dataclass
class Edge:
    waiter: str
    holder: str
    machine: str
    kind: str  # "held": holder sits on the machine; "after": holder is ahead in the plan order
    waiter_op: OpRef
    holder_op: OpRef

    def to_dict(self) -> dict:
        verb = "held by" if self.kind == "held" else "reserved for"
        return {
            "waiter": self.waiter,
            "holder": self.holder,
            "machine": self.machine,
            "kind": self.kind,
            "waiter_op": {"part": self.waiter_op[0], "step": self.waiter_op[1]},
            "holder_op": {"part": self.holder_op[0], "step": self.holder_op[1]},
            "text": f"{op_label(self.waiter_op)} needs {self.machine}, {verb} {op_label(self.holder_op)}",
        }


def wait_edges(scn: Scenario, plan: Plan, sim: SimResult) -> list[Edge]:
    edges = []
    for p, mc in sim.waiting.items():
        waiter_op = (p, sim.next_step[p])
        held = sim.holds.get(mc)
        if held is not None and held[0] != p:
            edges.append(Edge(p, held[0], mc, "held", waiter_op, held))
            continue
        if held is None:
            head = next(
                (q, s) for q, s in plan.order[mc] if s >= sim.next_step[q]
            )
            if head[0] != p:
                edges.append(Edge(p, head[0], mc, "after", waiter_op, head))
    return edges


def find_cycle(scn: Scenario, plan: Plan, sim: SimResult) -> list[Edge] | None:
    if sim.completed:
        return None
    edges = wait_edges(scn, plan, sim)
    g = nx.DiGraph()
    by_pair = {}
    for e in edges:
        g.add_edge(e.waiter, e.holder)
        by_pair[e.waiter, e.holder] = e
    cycles = list(nx.simple_cycles(g))
    if not cycles:
        raise RuntimeError("floor froze but the wait-for graph has no cycle")

    def rank(cyc):
        es = [by_pair[cyc[i], cyc[(i + 1) % len(cyc)]] for i in range(len(cyc))]
        return (sum(e.kind != "held" for e in es), len(es), sorted(cyc))

    best = min(cycles, key=rank)
    # rotate so the cycle starts at its smallest part id, for stable output
    i = best.index(min(best))
    best = best[i:] + best[:i]
    return [by_pair[best[k], best[(k + 1) % len(best)]] for k in range(len(best))]

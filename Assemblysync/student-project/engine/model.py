"""Scenario data model shared by the solver, simulator, detector and repair loop."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# Built-in examples ship here and are never overwritten.
SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios"
# Products the user creates, and edited copies of built-ins, live here.
USER_DIR = Path(os.environ.get("ASSEMBLYSYNC_USER_DIR", SCENARIO_DIR / "user"))


def builtin_names() -> set[str]:
    return {p.stem for p in SCENARIO_DIR.glob("*.json")}


def scenario_path(name: str) -> Path:
    """The file that is in effect: a user copy wins over the built-in."""
    user = USER_DIR / f"{name}.json"
    return user if user.exists() else SCENARIO_DIR / f"{name}.json"

# An operation is identified by (part id, step index starting at 0).
OpRef = tuple[str, int]


def op_label(op: OpRef, machine: str | None = None) -> str:
    part, step = op
    text = f"{part} step {step + 1}"
    return f"{text} ({machine})" if machine else text


@dataclass
class Scenario:
    name: str
    title: str
    machines: list[str]
    # part id -> ordered steps; each step maps eligible machine -> processing time
    parts: dict[str, list[dict[str, int]]]
    assembly_parts: list[str]
    assembly_time: int

    def ops(self) -> list[OpRef]:
        return [(p, s) for p, steps in self.parts.items() for s in range(len(steps))]

    def options(self, op: OpRef) -> dict[str, int]:
        return self.parts[op[0]][op[1]]

    def last_step(self, part: str) -> int:
        return len(self.parts[part]) - 1

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "custom": self.name not in builtin_names(),
            "edited": self.name in builtin_names() and (USER_DIR / f"{self.name}.json").exists(),
            "machines": self.machines,
            "parts": [
                {"id": p, "steps": [dict(opts) for opts in steps]}
                for p, steps in self.parts.items()
            ],
            "assembly": {"parts": self.assembly_parts, "time": self.assembly_time},
        }


def scenario_from_dict(data: dict, name: str) -> Scenario:
    parts = {p["id"]: [dict(s) for s in p["steps"]] for p in data["parts"]}
    assembly = data.get("assembly", {})
    return Scenario(
        name=name,
        title=data.get("title", name),
        machines=list(data["machines"]),
        parts=parts,
        assembly_parts=list(assembly.get("parts", list(parts))),
        assembly_time=int(assembly.get("time", 0)),
    )


def list_scenarios() -> list[str]:
    user = {p.stem for p in USER_DIR.glob("*.json")} if USER_DIR.exists() else set()
    return sorted(builtin_names() | user)


def load_scenario(name: str) -> Scenario:
    if name not in list_scenarios():
        raise KeyError(name)
    path = scenario_path(name)
    return scenario_from_dict(json.loads(path.read_text(encoding="utf-8")), name)


@dataclass(frozen=True)
class Rule:
    """`first` must finish on `machine` before `second` starts on it."""

    first: OpRef
    second: OpRef
    machine: str

    def text(self) -> str:
        return (
            f"{op_label(self.first)} goes before {op_label(self.second)} "
            f"on {self.machine}"
        )

    def to_dict(self) -> dict:
        return {
            "type": "order",
            "first": {"part": self.first[0], "step": self.first[1]},
            "second": {"part": self.second[0], "step": self.second[1]},
            "machine": self.machine,
            "text": self.text(),
        }

    @staticmethod
    def from_dict(d: dict) -> "Rule | Lock":
        if d.get("type") == "lock":
            return Lock(d["part"])
        return Rule(
            (d["first"]["part"], int(d["first"]["step"])),
            (d["second"]["part"], int(d["second"]["step"])),
            d["machine"],
        )


@dataclass(frozen=True)
class Lock:
    """The solver must plan `part` under the real floor rule: it has nowhere
    to wait, so it keeps each machine until its next machine is free."""

    part: str

    def text(self) -> str:
        return f"{self.part} has nowhere to wait: it keeps its machine until the next one is free"

    def to_dict(self) -> dict:
        return {"type": "lock", "part": self.part, "text": self.text()}


@dataclass
class Plan:
    assign: dict[OpRef, str]
    start: dict[OpRef, int]
    end: dict[OpRef, int]
    order: dict[str, list[OpRef]]
    makespan: int
    idle: int
    assembly_start: int = 0
    idle_by_machine: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "makespan": self.makespan,
            "idle": self.idle,
            "idle_by_machine": self.idle_by_machine,
            "assembly_start": self.assembly_start,
            "ops": [
                {
                    "part": op[0],
                    "step": op[1],
                    "machine": self.assign[op],
                    "start": self.start[op],
                    "end": self.end[op],
                }
                for op in sorted(self.assign, key=lambda o: (self.start[o], o))
            ],
        }

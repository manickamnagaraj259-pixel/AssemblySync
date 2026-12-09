"""Products the user types in: validation, saving and deleting scenario files."""
from __future__ import annotations

import json
import re

from .model import USER_DIR, builtin_names, list_scenarios

LIMITS = {"stations": 8, "parts": 30, "steps": 8, "minutes": 999, "name": 40}


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:40] or "product"


def _name(value, what: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{what} needs a name")
    if len(text) > LIMITS["name"]:
        raise ValueError(f"{what} name is longer than {LIMITS['name']} characters")
    return text


def _minutes(value, what: str, allow_zero: bool = False) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what}: time must be a whole number of minutes")
    low = 0 if allow_zero else 1
    if not low <= n <= LIMITS["minutes"]:
        raise ValueError(f"{what}: time must be between {low} and {LIMITS['minutes']} minutes")
    return n


def validate_product(data: dict) -> dict:
    """Return a clean scenario dict, or raise ValueError with a message a
    person can act on."""
    title = _name(data.get("title"), "The product")

    stations = [_name(s, "Every station") for s in data.get("machines") or []]
    if not stations:
        raise ValueError("Add at least one station")
    if len(stations) > LIMITS["stations"]:
        raise ValueError(f"At most {LIMITS['stations']} stations")
    if len(set(stations)) != len(stations):
        raise ValueError("Two stations have the same name")

    parts_in = data.get("parts") or []
    if not parts_in:
        raise ValueError("Add at least one part")
    if len(parts_in) > LIMITS["parts"]:
        raise ValueError(f"At most {LIMITS['parts']} parts")

    parts, seen = [], set()
    for p in parts_in:
        pid = _name(p.get("id"), "Every part")
        if pid in seen:
            raise ValueError(f"Two parts are called {pid}")
        seen.add(pid)
        steps_in = p.get("steps") or []
        if not steps_in:
            raise ValueError(f"{pid} needs at least one step")
        if len(steps_in) > LIMITS["steps"]:
            raise ValueError(f"{pid} has more than {LIMITS['steps']} steps")
        steps = []
        for i, s in enumerate(steps_in, 1):
            if not isinstance(s, dict) or len(s) != 1:
                raise ValueError(f"{pid} step {i} needs exactly one station")
            (station, minutes), = s.items()
            if station not in stations:
                raise ValueError(f"{pid} step {i} uses station '{station}', which is not in the list")
            steps.append({station: _minutes(minutes, f"{pid} step {i}")})
        parts.append({"id": pid, "steps": steps})

    asm = data.get("assembly") or {}
    asm_time = _minutes(asm.get("time", 0), "Assembly", allow_zero=True)
    return {
        "title": title,
        "custom": True,
        "machines": stations,
        "parts": parts,
        "assembly": {"parts": [p["id"] for p in parts], "time": asm_time},
    }


def _unique_name(title: str) -> str:
    base = slugify(title)
    taken = set(list_scenarios())
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def save_product(data: dict, name: str | None = None) -> str:
    """Save a product. With `name` the existing product is updated in place
    (for a built-in example, an edited copy is stored next to the original);
    without it a new product gets a fresh name from its title."""
    clean = validate_product(data)
    if name is not None:
        if name not in list_scenarios():
            raise KeyError(name)
    else:
        name = _unique_name(clean["title"])
    clean["custom"] = name not in builtin_names()
    USER_DIR.mkdir(parents=True, exist_ok=True)
    (USER_DIR / f"{name}.json").write_text(json.dumps(clean, indent=2), encoding="utf-8")
    return name


def delete_product(name: str) -> str:
    """Delete one of the user's products, or reset an edited built-in back to
    its original. Returns "deleted" or "reset"."""
    if name not in list_scenarios():
        raise KeyError(name)
    user = USER_DIR / f"{name}.json"
    if name in builtin_names():
        if not user.exists():
            raise ValueError("This example is already the original")
        user.unlink()
        return "reset"
    user.unlink()
    return "deleted"

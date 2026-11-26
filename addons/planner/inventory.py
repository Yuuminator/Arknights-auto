"""[ADD-ON] Stores what you own, read by MAA's Depot and OperBox scans.

MAA prints its scan results as JSON (`Depot: {...}`, `OperBox: {...}`); the job runner
hands each complete block to `save_scan`. Saved in data/inventory.json (not committed).
Manual edits from the panel are kept in the same file and override the scan.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "data" / "inventory.json"


def _read() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(FILE)


def save_scan(kind: str, payload: dict) -> bool:
    """kind 'Depot' or 'OperBox'; payload is MAA's callback JSON. Returns True if stored."""
    details = payload.get("details", payload)
    if not details.get("done"):
        return False
    d = _read()
    if kind == "Depot":
        data = details.get("data")
        items = json.loads(data) if isinstance(data, str) else (data or {})
        d["depot"] = {"items": {k: int(v) for k, v in items.items()}, "updated": time.time()}
        d.pop("manual_items", None)          # a fresh scan replaces manual corrections
    elif kind == "OperBox":
        own = {o["id"]: {"elite": o.get("elite", 0), "level": o.get("level", 1),
                         "potential": o.get("potential", 1)}
               for o in details.get("own_opers", [])}
        d["operators"] = {"owned": own, "updated": time.time()}
    else:
        return False
    _write(d)
    return True


def depot() -> dict[str, int]:
    d = _read()
    items = dict(d.get("depot", {}).get("items", {}))
    items.update(d.get("manual_items", {}))
    return items


def set_manual(item_id: str, count: int) -> None:
    d = _read()
    d.setdefault("manual_items", {})[item_id] = max(0, int(count))
    _write(d)


def owned_operator(cid: str) -> dict | None:
    return _read().get("operators", {}).get("owned", {}).get(cid)


def info() -> dict:
    d = _read()
    return {"depot_updated": d.get("depot", {}).get("updated"),
            "depot_kinds": len(d.get("depot", {}).get("items", {})),
            "operators_updated": d.get("operators", {}).get("updated"),
            "operators_owned": len(d.get("operators", {}).get("owned", {})),
            "manual_edits": len(d.get("manual_items", {}))}


def import_log(path: Path) -> dict:
    """Import scan results from a maa-cli log file (used once to load the first scan)."""
    import re
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    got = {}
    i = 0
    while i < len(lines):
        m = re.search(r"INFO \]\s+(Depot|OperBox): (\{.*)$", lines[i])
        if m:
            buf, depth = [m.group(2)], m.group(2).count("{") - m.group(2).count("}")
            i += 1
            while depth > 0 and i < len(lines):
                buf.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
            try:
                if save_scan(m.group(1), json.loads("\n".join(buf))):
                    got[m.group(1)] = True
            except ValueError:
                pass
            continue
        i += 1
    return got

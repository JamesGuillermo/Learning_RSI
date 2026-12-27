"""Read-only PEP 701 f-string checker (Python 3.11)."""
from __future__ import annotations
import json, os, re
from pathlib import Path
_BAD = re.compile(r"![rsa]\s+\}")
def scan_paths(paths: list[str]) -> dict[str, object]:
    hits = [{"path": str(Path(r)), "line": i} for r in paths if Path(r).is_file() for i, ln in enumerate(Path(r).read_text(encoding="utf-8", errors="replace").splitlines(), 1) if _BAD.search(ln)]
    return {"ok": not hits, "hit_count": len(hits), "hits": hits}
if __name__ == "__main__":
    raw = os.environ.get("CRSI_SKILL_ARGS_JSON", "{}")
    print(json.dumps(scan_paths(list((json.loads(raw) if raw.strip() else {}).get("paths", []))), sort_keys=True))

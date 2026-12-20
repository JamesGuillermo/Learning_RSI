from policy import CYCLE_CODE

def topo_sort(deps: dict[str, list[str]], prio: dict[str, int]) -> list[str]:
    rem = {k: set(v) for k, v in deps.items()}
    out: list[str] = []
    while rem:
        ready = [k for k, v in rem.items() if not v]
        if not ready:
            raise ValueError(CYCLE_CODE)
        pick = min(ready, key=lambda k: (-prio.get(k, 0), k))
        out.append(pick)
        del rem[pick]
        for v in rem.values():
            v.discard(pick)
    return out

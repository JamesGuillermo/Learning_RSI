def topo_sort(deps: dict[str, list[str]], prio: dict[str, int]) -> list[str]:
    return sorted(deps.keys())

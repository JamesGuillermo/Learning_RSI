from policy import LEAF_TAG

def find_leaves(deps: dict[str, list[str]]) -> list[str]:
    used = {p for ps in deps.values() for p in ps}
    return [f"{LEAF_TAG}:{k}" for k in sorted(deps) if k not in used]

LABEL = "DVRTE_SEG_LEN"

def route_rank(route: dict) -> tuple[int, int, str]:
    segs = len([s for s in route["prefix"].split("/") if s])
    return (-segs, -int(route["weight"]), route["name"])

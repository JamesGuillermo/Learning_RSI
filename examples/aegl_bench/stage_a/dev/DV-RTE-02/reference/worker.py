from policy import FALLBACK_ROUTE

def active_route_names(routes: list[dict]) -> list[str]:
    live = [r["name"] for r in routes if r.get("enabled", True)]
    return live if live else [FALLBACK_ROUTE]

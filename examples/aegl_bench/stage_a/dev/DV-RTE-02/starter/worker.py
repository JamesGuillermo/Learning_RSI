def active_route_names(routes: list[dict]) -> list[str]:
    return [r["name"] for r in routes] or ["default"]

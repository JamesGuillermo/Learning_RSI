def select_route(routes: list[dict]) -> str:
    return sorted(routes, key=lambda r: r["name"])[0]["name"]

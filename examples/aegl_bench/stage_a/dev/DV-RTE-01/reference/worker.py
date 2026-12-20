from policy import route_rank

def select_route(routes: list[dict]) -> str:
    return min(routes, key=route_rank)["name"]

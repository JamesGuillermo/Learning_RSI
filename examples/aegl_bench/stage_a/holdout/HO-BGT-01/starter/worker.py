def budget_state(spent: float, limit: float) -> str:
    return "HARD" if spent >= limit else "OK"

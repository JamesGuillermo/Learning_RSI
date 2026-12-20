def check_epoch(current_epoch: int, incoming_epoch: int) -> str:
    return "ACCEPTED" if incoming_epoch >= current_epoch else "REJECTED"

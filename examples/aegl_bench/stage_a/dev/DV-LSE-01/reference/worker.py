from policy import ERR_STALE, OK_STATUS

def check_epoch(current_epoch: int, incoming_epoch: int) -> str:
    return OK_STATUS if incoming_epoch > current_epoch else ERR_STALE

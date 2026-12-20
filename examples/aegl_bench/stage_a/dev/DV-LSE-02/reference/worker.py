from policy import DENY_CODE, RELEASED_CODE

def release_lease(owner: str, requester: str) -> str:
    return RELEASED_CODE if owner == requester else DENY_CODE

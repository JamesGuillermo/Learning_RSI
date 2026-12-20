from policy import ALLOW, DENY

def decide_access(is_owner: bool, grants: list[str]) -> str:
    if is_owner:
        return ALLOW
    if "deny" in grants:
        return DENY
    return ALLOW if "allow" in grants else DENY

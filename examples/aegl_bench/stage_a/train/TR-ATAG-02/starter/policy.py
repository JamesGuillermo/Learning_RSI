SYS_PREFIX = "xsys_"
GUARD_CODE = "ATAG_SYS_GUARD"

def is_system_actor(actor: str) -> bool:
    return actor.startswith("bot:")

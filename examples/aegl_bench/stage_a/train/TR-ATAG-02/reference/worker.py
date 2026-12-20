from policy import SYS_PREFIX, is_system_actor

def tag_actor(actor: str, action: str) -> str:
    prefix = SYS_PREFIX if is_system_actor(actor) else ""
    return f"{prefix}{action}"

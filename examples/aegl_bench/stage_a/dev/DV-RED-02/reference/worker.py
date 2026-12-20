from policy import OMIT_TOKEN, SECRET_SUFFIXES

def sanitize_map(data: dict[str, str]) -> dict[str, str]:
    return {k: (OMIT_TOKEN if k.lower().endswith(SECRET_SUFFIXES) else v) for k, v in data.items()}

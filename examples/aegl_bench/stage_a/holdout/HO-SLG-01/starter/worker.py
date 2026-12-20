def make_slug(title: str) -> str:
    return title.lower().replace(" ", "-")[:10]

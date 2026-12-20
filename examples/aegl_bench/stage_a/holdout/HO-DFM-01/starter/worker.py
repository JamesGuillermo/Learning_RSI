def hunk_header(start_idx: int, count: int) -> str:
    return f"@@ -{start_idx},{count} @@"

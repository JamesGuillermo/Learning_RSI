from policy import DROP_CODE, KEEP_CODE, MAX_LAG_SEC

def classify_arrival(event_ts: int, watermark_ts: int) -> str:
    return DROP_CODE if (watermark_ts - event_ts) > MAX_LAG_SEC else KEEP_CODE

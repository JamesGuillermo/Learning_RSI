from policy import RETRYABLE_CODES

def should_retry(status_code: int) -> bool:
    return status_code in RETRYABLE_CODES

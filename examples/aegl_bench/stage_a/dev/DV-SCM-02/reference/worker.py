from policy import SCHEMA_TAG

def wrap_payload(data: dict) -> dict:
    return {"schema": SCHEMA_TAG, "keys": sorted(data.keys()), "data": {k: data[k] for k in sorted(data)}}

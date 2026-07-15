import json
def json_payload(value: dict) -> bytes:
    data=json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()
    if len(data)>8192: raise ValueError("控制消息超过 8 KB")
    return data
def parse_json(data: bytes) -> dict:
    value=json.loads(data.decode("utf-8"))
    if not isinstance(value,dict): raise ValueError("控制消息必须是对象")
    return value

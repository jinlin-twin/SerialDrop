def encode(data: bytes) -> bytes:
    out=bytearray(); code_pos=0; out.append(0); code=1
    for value in data:
        if value == 0:
            out[code_pos]=code; code_pos=len(out); out.append(0); code=1
        else:
            out.append(value); code += 1
            if code == 0xFF:
                out[code_pos]=code; code_pos=len(out); out.append(0); code=1
    out[code_pos]=code
    return bytes(out)

def decode(data: bytes) -> bytes:
    if not data: raise ValueError("COBS 数据不能为空")
    out=bytearray(); index=0
    while index < len(data):
        code=data[index]
        if code == 0: raise ValueError("COBS 数据包含零字节")
        index += 1; end=index+code-1
        if end > len(data): raise ValueError("COBS 长度无效")
        out.extend(data[index:end]); index=end
        if code != 0xFF and index < len(data): out.append(0)
    return bytes(out)

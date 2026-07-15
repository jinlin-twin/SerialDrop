from dataclasses import dataclass
import struct, zlib
from app.constants import PROTOCOL_VERSION, HEADER_LEN, MAX_FRAME_SIZE, MessageType
from .cobs_codec import encode as cobs_encode, decode as cobs_decode

HEADER=struct.Struct("<BBBBIIIHH")
@dataclass(frozen=True)
class Frame:
    type: MessageType; transfer_id: int=0; seq: int=0; ack: int=0
    payload: bytes=b""; flags: int=0
    def raw(self):
        if len(self.payload)>MAX_FRAME_SIZE-24: raise ValueError("帧负载过大")
        head=HEADER.pack(PROTOCOL_VERSION,int(self.type),self.flags,HEADER_LEN,
                         self.transfer_id,self.seq,self.ack,len(self.payload),0)
        body=head+self.payload
        return body+struct.pack("<I",zlib.crc32(body)&0xffffffff)
    def encode(self): return cobs_encode(self.raw())+b"\0"
    @classmethod
    def from_raw(cls, raw: bytes):
        if len(raw)<24 or len(raw)>MAX_FRAME_SIZE: raise ValueError("帧长度无效")
        version,typ,flags,hlen,tid,seq,ack,plen,reserved=HEADER.unpack(raw[:20])
        if version!=PROTOCOL_VERSION or hlen!=HEADER_LEN or reserved!=0: raise ValueError("帧头无效")
        if len(raw)!=24+plen: raise ValueError("负载长度不匹配")
        expected=struct.unpack("<I",raw[-4:])[0]
        if zlib.crc32(raw[:-4])&0xffffffff != expected: raise ValueError("CRC32 校验失败")
        return cls(MessageType(typ),tid,seq,ack,raw[20:-4],flags)
    @classmethod
    def decode(cls, encoded: bytes): return cls.from_raw(cobs_decode(encoded.rstrip(b"\0")))

from enum import IntEnum, IntFlag

PROTOCOL_VERSION = 1
HEADER_LEN = 20
MAX_FRAME_SIZE = 4096
MAX_CONTROL_SIZE = 8192


class MessageType(IntEnum):
    PAIR_REQ = 0x01
    PAIR_ACCEPT = 0x02
    PAIR_REJECT = 0x03
    PAIR_CANCEL = 0x04
    DISCONNECT = 0x05

    FILE_OFFER = 0x10
    FILE_ACCEPT = 0x11
    FILE_REJECT = 0x12
    DATA = 0x13
    ACK = 0x14
    FINISH = 0x15
    RESULT = 0x16
    CANCEL = 0x17
    KEEPALIVE = 0x18
    BUSY = 0x19
    ERROR = 0x1A
    KEEPALIVE_ACK = 0x1B


class FrameFlags(IntFlag):
    NONE = 0
    ACK_REQUIRED = 1
    RETRANSMIT = 2

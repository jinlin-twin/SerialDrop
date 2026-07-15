import logging
from .frame import Frame
class FrameParser:
    def __init__(self, max_encoded_size=8192): self.buffer=bytearray(); self.max=max_encoded_size
    def feed(self, data: bytes):
        self.buffer.extend(data); frames=[]
        while True:
            try: end=self.buffer.index(0)
            except ValueError:
                if len(self.buffer)>self.max:
                    logging.warning("丢弃超长未分隔帧"); self.buffer.clear()
                break
            packet=bytes(self.buffer[:end]); del self.buffer[:end+1]
            if not packet: continue
            try: frames.append(Frame.decode(packet))
            except (ValueError, KeyError) as exc: logging.warning("丢弃无效帧: %s",exc)
        return frames

import hashlib
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest

from app.board import BoardManager
from app.constants import MessageType
from app.models import AppState, BoardMessage, IncomingFileOffer, IncomingPairRequest, PairState
from app.protocol.cobs_codec import decode as cobs_decode, encode as cobs_encode
from app.protocol.engine import ProtocolEngine
from app.protocol.frame import Frame
from app.transfer.manager import TransferManager
from app.transports.memory_transport import create_memory_link


def wait_until(cond, timeout=5.0, interval=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(interval)
    return False


def make_pair_engines(drop_rate=0.0, corrupt_once=False, timeout=0.35):
    ta, tb = create_memory_link(drop_rate=drop_rate, corrupt_once=corrupt_once)
    ea = ProtocolEngine(ta, device_name="PC-A", chunk_size=256, window_size=4, timeout=timeout, max_retries=8)
    eb = ProtocolEngine(tb, device_name="PC-B", chunk_size=256, window_size=4, timeout=timeout, max_retries=8)
    ea.start()
    eb.start()
    ta.connect()
    tb.connect()
    return ta, tb, ea, eb


def pair_two(ea: ProtocolEngine, eb: ProtocolEngine):
    received_req: list[IncomingPairRequest] = []
    eb.on_pair_request = lambda req: received_req.append(req)
    sid = ea.request_pair()
    assert wait_until(lambda: len(received_req) == 1)
    assert received_req[0].session_id == sid
    eb.accept_pair(received_req[0].session_id)
    assert wait_until(lambda: ea.ready and eb.ready)


def test_cobs_and_frame_crc32():
    payload = b"\x00hello\x00world\xff" * 10
    raw = cobs_encode(payload)
    assert b"\x00" not in raw
    assert cobs_decode(raw) == payload

    f = Frame(MessageType.DATA, transfer_id=123, seq=7, ack=0, payload=b"abc123")
    encoded = f.encode()
    decoded = Frame.decode(encoded)
    assert decoded == f

    # 篡改后应当 CRC32 失败
    ba = bytearray(f.raw())
    ba[5] ^= 0x55
    with pytest.raises(ValueError):
        Frame.from_raw(bytes(ba))


def test_pairing_accept_and_unpair():
    ta, tb, ea, eb = make_pair_engines()
    try:
        reqs: list[IncomingPairRequest] = []
        unpaired_reasons: list[str] = []
        eb.on_pair_request = lambda r: reqs.append(r)
        eb.on_unpaired = lambda r: unpaired_reasons.append(r)

        sid = ea.request_pair()
        assert ea.pair_state == PairState.REQUESTING
        assert wait_until(lambda: len(reqs) == 1 and eb.pair_state == PairState.INCOMING)
        assert reqs[0].peer_name == "PC-A"
        assert reqs[0].session_id == sid

        eb.accept_pair(reqs[0].session_id)
        assert wait_until(lambda: ea.ready and eb.ready)
        assert ea.peer_name == "PC-B"
        assert eb.peer_name == "PC-A"

        ea.unpair("测试断开")
        assert ea.pair_state == PairState.LISTENING
        assert wait_until(lambda: eb.pair_state == PairState.LISTENING and len(unpaired_reasons) == 1)
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_pairing_reject():
    ta, tb, ea, eb = make_pair_engines()
    try:
        reqs: list[IncomingPairRequest] = []
        cancelled: list[str] = []
        eb.on_pair_request = lambda r: reqs.append(r)
        ea.on_pair_cancelled = lambda reason: cancelled.append(reason)

        ea.request_pair()
        assert wait_until(lambda: len(reqs) == 1)
        eb.reject_pair(reqs[0].session_id, "用户拒绝配对")
        assert wait_until(lambda: ea.pair_state == PairState.LISTENING and len(cancelled) == 1)
        assert "拒绝" in cancelled[0]
        assert eb.pair_state == PairState.LISTENING
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_pairing_cancel_by_requester():
    ta, tb, ea, eb = make_pair_engines()
    try:
        reqs: list[IncomingPairRequest] = []
        b_cancelled: list[str] = []
        eb.on_pair_request = lambda r: reqs.append(r)
        eb.on_pair_cancelled = lambda reason: b_cancelled.append(reason)

        ea.request_pair()
        assert wait_until(lambda: len(reqs) == 1 and eb.pair_state == PairState.INCOMING)
        ea.cancel_pair_request()
        assert ea.pair_state == PairState.LISTENING
        assert wait_until(lambda: eb.pair_state == PairState.LISTENING and len(b_cancelled) == 1)
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_simultaneous_pair_request_no_deadlock():
    ta, tb, ea, eb = make_pair_engines()
    try:
        ea.request_pair()
        eb.request_pair()
        assert wait_until(lambda: ea.ready and eb.ready, timeout=5.0)
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_interactive_file_transfer_custom_save_dir(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)

        default_recv = tmp_path / "default_recv"
        custom_recv = tmp_path / "custom_recv"
        src_file = tmp_path / "demo_payload.bin"
        raw = os.urandom(32000)
        src_file.write_bytes(raw)

        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=False)
        mb = TransferManager(eb, default_recv, auto_accept=False)

        offers: list[IncomingFileOffer] = []
        mb.on_file_offer = lambda o: offers.append(o)

        ma.send_path(src_file)
        assert wait_until(lambda: len(offers) == 1)
        assert offers[0].name == "demo_payload.bin"
        assert offers[0].size == len(raw)

        mb.accept_incoming_offer(offers[0].transfer_id, custom_recv)
        assert wait_until(
            lambda: ma.current and ma.current.state == AppState.COMPLETED and mb.current and mb.current.state == AppState.COMPLETED,
            timeout=10.0,
        )
        saved = custom_recv / "demo_payload.bin"
        assert saved.exists()
        assert saved.read_bytes() == raw
        assert not (default_recv / "demo_payload.bin").exists()
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_reject_file_offer(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        src_file = tmp_path / "nope.txt"
        src_file.write_text("hello", encoding="utf-8")

        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=False)
        mb = TransferManager(eb, tmp_path / "b_recv", auto_accept=False)
        offers: list[IncomingFileOffer] = []
        mb.on_file_offer = lambda o: offers.append(o)

        ma.send_path(src_file)
        assert wait_until(lambda: len(offers) == 1)
        mb.reject_incoming_offer(offers[0].transfer_id, "不想接收此文件")
        assert wait_until(lambda: ma.current and ma.current.state == AppState.FAILED)
        assert mb.current.state == AppState.CANCELLED
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_folder_transfer_auto_extract_integrity(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        folder = tmp_path / "my_docs"
        (folder / "sub").mkdir(parents=True)
        (folder / "a.txt").write_text("alpha", encoding="utf-8")
        (folder / "sub" / "b.bin").write_bytes(b"\x01\x02\x03\x04" * 500)

        recv_dir = tmp_path / "recv"
        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=True)
        mb = TransferManager(eb, recv_dir, auto_accept=True)

        ma.send_path(folder)
        assert wait_until(
            lambda: ma.current and ma.current.state == AppState.COMPLETED and mb.current and mb.current.state == AppState.COMPLETED,
            timeout=10.0,
        )
        extracted = recv_dir / "my_docs"
        assert extracted.is_dir()
        assert not (recv_dir / "my_docs.zip").exists()
        assert (extracted / "a.txt").read_text(encoding="utf-8") == "alpha"
        assert (extracted / "sub" / "b.bin").read_bytes() == b"\x01\x02\x03\x04" * 500
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_low_baudrate_adaptive_timeout():
    ta, tb = create_memory_link()
    e_slow = ProtocolEngine(ta, device_name="SlowPC", chunk_size=1024, window_size=8, timeout=1.5, baudrate=9600)
    # 9600 bps 下 8 帧 1KB 数据线上传输时间约 8.8s，自适应超时应显著大于 8.8s
    assert e_slow.timeout > 10.0
    assert e_slow.keepalive_timeout > e_slow.timeout * 2


def test_multi_file_queue_and_session_auto_accept(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        files = []
        for idx in range(3):
            f = tmp_path / f"batch_{idx}.txt"
            f.write_text(f"payload-{idx}-" * 120, encoding="utf-8")
            files.append(f)

        session_dir = tmp_path / "session_recv"
        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=False)
        mb = TransferManager(eb, tmp_path / "default_recv", auto_accept=False)

        offers: list[IncomingFileOffer] = []
        records = []
        mb.on_file_offer = lambda o: offers.append(o)
        mb.on_record = lambda r: records.append(r)

        ma.enqueue_paths(files)
        # 首个文件触发弹窗询问；用户开启本次连接自动接收后，其余 2 个文件无需再次弹窗自动完成
        assert wait_until(lambda: len(offers) == 1)
        mb.set_session_auto_accept(session_dir)
        mb.accept_incoming_offer(offers[0].transfer_id, session_dir)

        assert wait_until(lambda: len(records) == 3, timeout=12.0)
        assert len(offers) == 1
        for idx, src in enumerate(files):
            saved = session_dir / f"batch_{idx}.txt"
            assert saved.exists()
            assert saved.read_text(encoding="utf-8") == src.read_text(encoding="utf-8")
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_simultaneous_send_tie_break(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        fa = tmp_path / "from_a.txt"
        fb = tmp_path / "from_b.txt"
        fa.write_text("hello-from-A" * 100, encoding="utf-8")
        fb.write_text("hello-from-B" * 100, encoding="utf-8")

        recv_a = tmp_path / "recv_a"
        recv_b = tmp_path / "recv_b"
        ma = TransferManager(ea, recv_a, auto_accept=True)
        mb = TransferManager(eb, recv_b, auto_accept=True)

        ma.send_path(fa)
        mb.send_path(fb)

        assert wait_until(
            lambda: (recv_b / "from_a.txt").exists() and (recv_a / "from_b.txt").exists(),
            timeout=15.0,
        )
        assert (recv_b / "from_a.txt").read_text(encoding="utf-8") == fa.read_text(encoding="utf-8")
        assert (recv_a / "from_b.txt").read_text(encoding="utf-8") == fb.read_text(encoding="utf-8")
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_cancel_mid_transfer_and_resend(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines(timeout=0.3)
    try:
        pair_two(ea, eb)
        big = tmp_path / "big.bin"
        big.write_bytes(os.urandom(120000))
        small = tmp_path / "small.txt"
        small.write_text("after-cancel-ok", encoding="utf-8")

        recv_dir = tmp_path / "recv"
        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=True)
        mb = TransferManager(eb, recv_dir, auto_accept=True)

        ma.send_path(big)
        assert wait_until(lambda: ma.current and ma.current.state == AppState.SENDING and ma.current.transferred > 1000)
        ma.cancel("主动中止")
        assert wait_until(lambda: ma.current.state == AppState.CANCELLED and mb.current.state == AppState.CANCELLED)
        assert ea.pending_count(ma.current.transfer_id) == 0

        # 取消后立即可进行下一轮传输
        ma.send_path(small)
        assert wait_until(lambda: ma.current.state == AppState.COMPLETED and mb.current.state == AppState.COMPLETED, timeout=8.0)
        assert (recv_dir / "small.txt").read_text(encoding="utf-8") == "after-cancel-ok"
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_resume_and_retransmission_recovery(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines(drop_rate=0.0, corrupt_once=True, timeout=0.25)
    try:
        pair_two(ea, eb)
        data = os.urandom(40960)
        src = tmp_path / "resume_target.bin"
        src.write_bytes(data)

        recv_dir = tmp_path / "recv"
        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=True)
        mb = TransferManager(eb, recv_dir, auto_accept=True)

        # 第一次发送：传输部分后手动取消，保留 .part 断点
        ma.send_path(src)
        assert wait_until(lambda: mb.current and mb.current.state == AppState.RECEIVING and mb.current.transferred >= 4096)
        ma.cancel("模拟中断")
        assert wait_until(lambda: ma.current.state == AppState.CANCELLED and mb.current.state == AppState.CANCELLED)
        part_file = recv_dir / "resume_target.bin.part"
        assert part_file.exists() and part_file.stat().st_size >= 4096

        # 第二次发送同一文件，验证从断点续传，同时触发丢包重传恢复
        resume_seqs: list[int] = []
        orig_send_control = mb.engine.send_control

        def spy_send_control(typ, value, transfer_id=0, seq=0, ack=0):
            if typ == MessageType.FILE_ACCEPT and "resume_seq" in value:
                resume_seqs.append(int(value["resume_seq"]))
            return orig_send_control(typ, value, transfer_id, seq, ack)

        mb.engine.send_control = spy_send_control
        ta.drop_next_data_frames = 2
        ma.send_path(src)
        assert wait_until(
            lambda: ma.current.name == "resume_target.bin"
            and ma.current.state == AppState.COMPLETED
            and mb.current.state == AppState.COMPLETED,
            timeout=15.0,
        )
        assert resume_seqs and resume_seqs[0] > 0
        final_file = recv_dir / "resume_target.bin"
        assert final_file.exists()
        assert hashlib.sha256(final_file.read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest()
        assert not part_file.exists()
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_board_post_and_delivery_ack():
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        ba = BoardManager(device_name="PC-A")
        bb = BoardManager(device_name="PC-B")
        ba.attach_engine(ea)
        bb.attach_engine(eb)

        delivered: list[int] = []
        ba.on_message_delivered = lambda mid: delivered.append(mid)

        msg_a = ba.post_text("你好，测试一条短留言！\n第二行内容。")
        assert wait_until(lambda: len(bb.messages) == 1 and msg_a.msg_id in delivered)
        assert bb.messages[0].text == "你好，测试一条短留言！\n第二行内容。"
        assert bb.messages[0].sender == "PC-A"
        assert bb.messages[0].is_local is False
        assert ba.messages[0].delivered is True

        msg_b = bb.post_text("收到！这边回复一条。")
        assert wait_until(lambda: len(ba.messages) == 2 and ba.messages[1].text == "收到！这边回复一条。")
        assert wait_until(lambda: bb.messages[-1].msg_id == msg_b.msg_id and bb.messages[-1].delivered is True)
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_board_long_text_chunking_and_retransmit():
    ta, tb, ea, eb = make_pair_engines(drop_rate=0.0, corrupt_once=True, timeout=0.25)
    try:
        pair_two(ea, eb)
        ba = BoardManager(device_name="PC-A")
        bb = BoardManager(device_name="PC-B")
        ba.attach_engine(ea)
        bb.attach_engine(eb)

        long_text = "串口公共留言板长文本分片与重传测试-0123456789\n" * 160
        assert len(long_text.encode("utf-8")) > 6000

        delivered: list[int] = []
        ba.on_message_delivered = lambda mid: delivered.append(mid)
        ta.drop_next_data_frames = 2

        sent = ba.post_text(long_text)
        assert wait_until(lambda: len(bb.messages) == 1 and sent.msg_id in delivered, timeout=12.0)
        assert bb.messages[0].text == long_text
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_board_delete_and_clear_sync():
    ta, tb, ea, eb = make_pair_engines()
    try:
        pair_two(ea, eb)
        ba = BoardManager(device_name="PC-A")
        bb = BoardManager(device_name="PC-B")
        ba.attach_engine(ea)
        bb.attach_engine(eb)

        m1 = ba.post_text("第一条留言")
        m2 = bb.post_text("第二条留言")
        assert wait_until(lambda: len(ba.messages) == 2 and len(bb.messages) == 2)

        # 单条删除双机同步
        ba.delete_message(m1.msg_id)
        assert wait_until(lambda: len(ba.messages) == 1 and len(bb.messages) == 1)
        assert bb.messages[0].msg_id == m2.msg_id

        # 抓取一次清屏帧模拟重复重传
        captured_clear = []
        orig_send = ea.send

        def spy_send(frame, track=False):
            if frame.type == MessageType.BOARD_CLEAR:
                captured_clear.append(frame)
            return orig_send(frame, track=track)

        ea.send = spy_send
        ba.clear_board()
        assert wait_until(lambda: len(ba.messages) == 0 and len(bb.messages) == 0 and len(captured_clear) == 1)

        # 清屏后再发一条新留言，然后重放旧 BOARD_CLEAR，验证幂等不误删新留言
        m3 = ba.post_text("清屏后的新留言")
        assert wait_until(lambda: len(bb.messages) == 1 and bb.messages[0].msg_id == m3.msg_id)
        bb.handle_frame(captured_clear[0])
        assert len(bb.messages) == 1 and bb.messages[0].text == "清屏后的新留言"
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_board_concurrent_with_file_transfer(tmp_path: Path):
    ta, tb, ea, eb = make_pair_engines(timeout=0.3)
    try:
        pair_two(ea, eb)
        ba = BoardManager(device_name="PC-A")
        bb = BoardManager(device_name="PC-B")
        ba.attach_engine(ea)
        bb.attach_engine(eb)

        src = tmp_path / "big_concurrent.bin"
        raw = os.urandom(96000)
        src.write_bytes(raw)
        recv_dir = tmp_path / "recv"

        ma = TransferManager(ea, tmp_path / "a_recv", auto_accept=True)
        mb = TransferManager(eb, recv_dir, auto_accept=True)

        ma.send_path(src)
        assert wait_until(lambda: ma.current and ma.current.state == AppState.SENDING)

        # 在文件传输进行中并发互发文本留言
        ba.post_text("文件正在发送中，这是留言板消息！")
        bb.post_text("收到，文件传输中也可以聊文本。")

        assert wait_until(
            lambda: ma.current.state == AppState.COMPLETED
            and mb.current.state == AppState.COMPLETED
            and len(bb.messages) >= 2
            and len(ba.messages) >= 2,
            timeout=15.0,
        )
        saved = recv_dir / "big_concurrent.bin"
        assert saved.exists() and saved.read_bytes() == raw
        assert any("文件正在发送中" in m.text for m in bb.messages)
        assert any("也可以聊文本" in m.text for m in ba.messages)
    finally:
        ea.stop()
        eb.stop()
        ta.disconnect()
        tb.disconnect()


def test_board_ephemeral_on_restart():
    b1 = BoardManager(device_name="PC-A")
    b1.messages.append(BoardMessage(1, "PC-A", "重启前消息", "12:00:00", True))
    assert len(b1.messages) == 1
    # 模拟重启：重新创建 BoardManager，内存中为空
    b2 = BoardManager(device_name="PC-A")
    assert b2.messages == []


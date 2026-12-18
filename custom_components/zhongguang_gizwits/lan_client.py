"""机智云 GAgent 局域网协议客户端（不经云端）。

协议要点（均已在本机 product_key 2deb4968… 上实测复验）：

帧格式::

    ┌────────────┬──────────────┬───────┬─────────┬──────────────┐
    │ 魔术字 4B  │ 长度 varint  │ flag  │ cmd 2B  │ payload      │
    │ 00 00 00 03│ LEB128       │ 1B    │ 大端    │ 命令相关     │
    └────────────┴──────────────┴───────┴─────────┴──────────────┘

    长度字段统计 flag + cmd + payload，不含魔术字与长度字段自身。
    长度 >127 时是 2 字节（例如全量快照 720 = d0 05），不能只按 1 字节解析。

端口：UDP 12414 发现 / TCP 12416 会话。

数据点编码（protocolType = var_len）::

    body = [ flags : ceil(N/8) 字节 ][ values ]
    flags 字节倒序 + 字节内 LSB 优先：
        flags[len(flags) - 1 - (id // 8)] |= 1 << (id % 8)
    values 只含 flags 置位的点，bool 连续位流在最前，其后按 id 升序排列数值。

本机 764 个点：bool 404（id 0–403）、uint8 151（id 404–554）、uint16 209（id 555–763），
flags 固定 96 字节，全量 values 620 字节。

⚠️ 数值字节序：官方文档写小端，但本机 MCU 固件实测是**大端**
（大端 360/360 落在 schema 区间内，小端 297/360）。这里默认大端，可用 byteorder 覆盖。
"""
from __future__ import annotations

import asyncio
import logging
import struct
from typing import Any, Callable, Iterable

_LOGGER = logging.getLogger(__name__)

MAGIC = b"\x00\x00\x00\x03"
DISCOVERY_PORT = 12414
LAN_PORT = 12416

CMD_DISCOVER_REQ = 0x0003
CMD_DISCOVER_ACK = 0x0004
CMD_PASSCODE_REQ = 0x0006
CMD_PASSCODE_ACK = 0x0007
CMD_LOGIN_REQ = 0x0008
CMD_LOGIN_ACK = 0x0009
CMD_PING = 0x0015
CMD_PONG = 0x0016
CMD_TRANSMIT = 0x0090
CMD_REPORT = 0x0091
CMD_CONTROL = 0x0093
CMD_CONTROL_ACK = 0x0094

ACTION_READ_FULL = 0x12   # 0x90 的 payload：请求全量快照
ACTION_READ_DELTA = 0x02  # 0x90 的 payload：请求增量（只回变化的点）
ACTION_REPLY = 0x13       # 0x91 的 action：MCU 回复（全量）
ACTION_PUSH = 0x14        # 0x91 的 action：MCU 主动上报（增量）

HEARTBEAT_INTERVAL = 10.0

# ---------------------------------------------------------------- 数据点表
#
# name -> (id, kind, ratio, addition)
#   kind: "bool" | "u8" | "u16"
#   物理值 = raw * ratio + addition（与云端 attr 的取值方式一致，
#   因此上层 coordinator/sensor 不需要为本地模式做任何换算）
#
# 只收录集成实际用到的字段；其余点位按 id 区间解码即可（见 DP_BOOL_MAX 等）。
DP_ATTRS: dict[str, tuple[int, str, float, float]] = {
    "Cmd_Power": (7, "bool", 1, 0),
    "Ctrl_RoomTemp": (9, "bool", 1, 0),
    "Mst_ACAntiFreeze": (30, "bool", 1, 0),
    "Mst_RemotePwrOff": (31, "bool", 1, 0),
    "Mst_ACElecHeat": (32, "bool", 1, 0),
    "Slv1__ACPump": (34, "bool", 1, 0),
    "Slv1_C1_DefAC": (42, "bool", 1, 0),
    "Slv1_FourWay": (50, "bool", 1, 0),
    "Slv1_EviHyd": (58, "bool", 1, 0),
    "Slv1_CompDriverFail": (97, "bool", 1, 0),
    "Slv1_PComOverHeatHalt": (101, "bool", 1, 0),
    "Err_Unit": (382, "bool", 1, 0),
    "Data_MachineCode": (404, "u8", 1, 1),
    "Data_RunState": (405, "u8", 1, 0),
    "Slv1_CompRunFreq": (406, "u8", 1, 0),
    "Slv1_DCPump": (414, "u8", 1, 0),
    "Para_ColdSetTemp": (422, "u8", 1, -15),
    "Para_WaterTankSetTemp": (423, "u8", 1, 25),
    "Para_HeatSetTemp": (424, "u8", 1, 20),
    "Para_Mode": (428, "u8", 1, 1),
    "Data_RoomTemp": (555, "u16", 0.1, -50),
    "Slv1_Tao": (556, "u16", 0.1, -50),
    "Data_InWaterTemp": (564, "u16", 0.1, -50),
    "Slv1_ToutAC": (565, "u16", 0.1, -50),
    "Slv1_TinAC": (573, "u16", 0.1, -50),
    "Data_TankTemp": (581, "u16", 0.1, -50),
    "Slv1_DcFan1Spd1": (582, "u16", 1, 0),
    "Slv1_DcFan2Spd1": (590, "u16", 1, 0),
    "Slv1_C1_ExvColdSteb": (598, "u16", 1, -500),
    "Slv1_C1_ExvHotSteb": (606, "u16", 1, -500),
    "Slv1_C1_Td": (622, "u16", 0.1, -50),
    "Slv1_C1_Ts": (630, "u16", 0.1, -50),
    "Slv1_C1_Tdef": (638, "u16", 0.1, -50),
    "Slv1_C1_Tc": (646, "u16", 0.1, -50),
    "Slv1_Pd_t": (654, "u16", 0.1, -50),
    "Slv1_InAcU1": (662, "u16", 0.1, 0),
    "Slv1_InAcI1": (670, "u16", 0.1, 0),
    "Slv1_CompPhaseI1": (678, "u16", 0.1, 0),
    "Slv1_BusbarU1": (686, "u16", 0.1, 0),
    "Slv1_DriverTemp1": (694, "u16", 0.1, -50),
    "Slv1_PimTemp1": (702, "u16", 0.1, -50),
    "Slv1_SoftVer": (710, "u16", 0.01, 0),
    "Ctrl_SoftVer": (718, "u16", 0.01, 0),
    "Para_RoomSetTemp": (739, "u16", 0.1, 0),
    "Para_Rev2": (742, "u16", 1, 0),
    "Para_ColdSetTemp1": (743, "u16", 0.1, -15),
    "Para_WaterTankSetTemp1": (744, "u16", 0.1, 0),
    "Para_HeatSetTemp1": (745, "u16", 0.1, 0),
}

DP_BY_ID = {v[0]: (k, v[1], v[2], v[3]) for k, v in DP_ATTRS.items()}

# 本机 schema 的 id 布局（决定解码时每个 id 占几个字节）
DP_COUNT = 764
DP_BOOL_MAX = 403    # id 0–403   : bool
DP_U8_MAX = 554      # id 404–554 : uint8
DP_U16_MAX = 763     # id 555–763 : uint16

FLAG_BYTES = (DP_COUNT + 7) // 8          # 96
BOOL_COUNT = DP_BOOL_MAX + 1              # 404
BOOL_BIT_BYTES = (BOOL_COUNT + 7) // 8    # 51
U8_COUNT = DP_U8_MAX - DP_BOOL_MAX        # 151
U16_COUNT = DP_U16_MAX - DP_U8_MAX        # 209
FULL_VALUE_BYTES = BOOL_BIT_BYTES + U8_COUNT + U16_COUNT * 2   # 620

# 可写点位（schema 里 type = status_writable）
WRITABLE_BOOL_MAX = 29                    # id 0–29
WRITABLE_U8_RANGE = (422, 554)            # 连续
WRITABLE_U16_RANGE = (739, 763)           # 连续


class LanError(Exception):
    """局域网通信失败。"""


class LanAuthError(LanError):
    """passcode 或登录被设备拒绝。"""


# ---------------------------------------------------------------- 帧编解码


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def build_frame(cmd: int, payload: bytes = b"") -> bytes:
    body = b"\x00" + struct.pack(">H", cmd) + payload
    return MAGIC + _varint(len(body)) + body


def id_of(name: str) -> int | None:
    item = DP_ATTRS.get(name)
    return item[0] if item else None


def _kind_of(attr_id: int) -> str:
    if attr_id <= DP_BOOL_MAX:
        return "bool"
    if attr_id <= DP_U8_MAX:
        return "u8"
    return "u16"


def _size_of(attr_id: int) -> int:
    kind = _kind_of(attr_id)
    return 0 if kind == "bool" else (1 if kind == "u8" else 2)


def _flagged_ids(flags: bytes) -> list[int]:
    """按 flags 还原置位的数据点 id（字节倒序 + 字节内 LSB 优先）。"""
    ids: list[int] = []
    for i, byte in enumerate(flags):
        if not byte:
            continue
        base = (len(flags) - 1 - i) * 8
        for bit in range(8):
            if byte >> bit & 1:
                attr_id = base + bit
                if attr_id < DP_COUNT:
                    ids.append(attr_id)
    ids.sort()
    return ids


BOOL_LAYOUT_BITMAP = "bitmap"   # 全量快照：固定 BOOL_BIT_BYTES 字节，bit 位置 = 数据点 id
BOOL_LAYOUT_PACKED = "packed"   # 增量上报：紧凑位流，按本次置位的 bool 顺序排


def decode_body(
    body: bytes,
    byteorder: str = "big",
    bool_layout: str | None = None,
) -> dict[int, int]:
    """解出 body 里的 {id: raw}。

    ⚠️ 本机固件对 bool 段用了**两套不同布局**（真机实测确认）：

    - 全量快照（0x91 action 0x13）：值段 620 字节，bool 段是固定
      ``BOOL_BIT_BYTES``(51) 字节的**大端位图**，字节内 LSB 优先，bit 位置直接
      对应数据点 id（id7=Cmd_Power 在最后一字节的 bit7）。
    - 增量上报（action 0x14）：bool 段是**紧凑位流**，宽度 = ceil(本次置位 bool
      个数/8)，一个未上报的 bool 一个字节都不占。

    早期实现统一按紧凑位流解，导致全量快照里的 ``Cmd_Power`` 被解成 0，
    HA 里表现为「点开外机开关立刻回弹」。
    """
    if len(body) < FLAG_BYTES:
        raise LanError(f"数据体过短（{len(body)} 字节）")
    flags = body[:FLAG_BYTES]
    vals = body[FLAG_BYTES:]
    ids = _flagged_ids(flags)
    bool_ids = [i for i in ids if i <= DP_BOOL_MAX]
    num_ids = [i for i in ids if i > DP_BOOL_MAX]

    if bool_layout is None:
        # 没显式指定时按长度判断：全量快照的值段长度是固定 620 字节
        bool_layout = (
            BOOL_LAYOUT_BITMAP if len(vals) == FULL_VALUE_BYTES else BOOL_LAYOUT_PACKED
        )

    out: dict[int, int] = {}

    if bool_layout == BOOL_LAYOUT_BITMAP:
        if len(vals) < BOOL_BIT_BYTES:
            raise LanError("数据体被截断（bool 位图段）")
        for attr_id in bool_ids:
            byte_i = BOOL_BIT_BYTES - 1 - (attr_id >> 3)
            out[attr_id] = (vals[byte_i] >> (attr_id & 7)) & 1
        off = BOOL_BIT_BYTES
    else:
        # 紧凑位流（LSB 优先），跨字节不间断；末尾不足 8 位也占满一个字节
        for idx, attr_id in enumerate(bool_ids):
            byte_i = idx >> 3
            if byte_i >= len(vals):
                raise LanError("数据体被截断（bool 段）")
            out[attr_id] = (vals[byte_i] >> (idx & 7)) & 1
        off = (len(bool_ids) + 7) // 8

    for attr_id in num_ids:
        size = _size_of(attr_id)
        if off + size > len(vals):
            raise LanError("数据体被截断（数值段）")
        out[attr_id] = int.from_bytes(vals[off:off + size], byteorder)
        off += size

    if off != len(vals):
        # 长度对不上说明 schema 与固件不一致，解出的值不可信
        raise LanError(f"数据体长度不匹配：用了 {off} / 共 {len(vals)} 字节")
    return out


def to_attrs(raw: dict[int, int]) -> dict[str, int | float]:
    """{id: raw} → {云端字段名: 物理值}，物理值算法与云端 attr 完全一致。"""
    attrs: dict[str, int | float] = {}
    for attr_id, value in raw.items():
        item = DP_BY_ID.get(attr_id)
        if item is None:
            continue
        name, kind, ratio, addition = item
        if kind == "bool":
            attrs[name] = int(value)
            continue
        scaled = value * ratio + addition
        attrs[name] = int(round(scaled)) if ratio == 1 else round(scaled, 3)
    return attrs


def _raw_of(attr_id: int, physical: float, ratio: float, addition: float) -> int:
    raw = int(round((float(physical) - addition) / ratio))
    kind = _kind_of(attr_id)
    if kind == "bool":
        return 1 if raw else 0
    if kind == "u8":
        return max(0, min(255, raw))
    return max(0, min(65535, raw))


def build_control_payload(
    values: dict[str, float | int | bool], byteorder: str = "big"
) -> bytes:
    """构造控制 payload：0x11 + flags(96B) + 仅被置位的可写点值。

    ⚠️ 值段的 bool 段宽度 = ceil(本次置位的 bool 个数 / 8)，**不是**所有可写 bool 的
    总宽度。这一点由读取帧反证：一次只上报 5 个数值点的增量帧，值段就是 10 字节，
    一个 bool 字节都没有（见 decode_body 的同一规则）。
    早期实现固定留 4 字节 bool 段，会让设备把多出来的零字节当成数值段开头，
    导致下发后读回的是错值（实测写入 47.0 读回 22.0、模式被误改）。
    """
    writable: list[tuple[int, int]] = []   # (id, raw)
    for name, physical in values.items():
        item = DP_ATTRS.get(name)
        if item is None:
            raise LanError(f"未知数据点：{name}")
        attr_id, kind, ratio, addition = item
        if not _is_writable(attr_id):
            raise LanError(f"数据点 {name}(id={attr_id}) 不是可写点")
        writable.append((attr_id, _raw_of(attr_id, physical, ratio, addition)))
    if not writable:
        raise LanError("没有要下发的数据点")
    writable.sort()

    flags = bytearray(FLAG_BYTES)
    for attr_id, _ in writable:
        flags[FLAG_BYTES - 1 - (attr_id // 8)] |= 1 << (attr_id % 8)

    bool_items = [(i, r) for i, r in writable if _kind_of(i) == "bool"]
    numeric_items = [(i, r) for i, r in writable if _kind_of(i) != "bool"]

    vals = bytearray()
    if bool_items:
        bool_bytes = bytearray((len(bool_items) + 7) // 8)
        for idx, (_attr_id, raw) in enumerate(bool_items):
            if raw:
                bool_bytes[idx >> 3] |= 1 << (idx & 7)
        vals += bool_bytes
    for attr_id, raw in numeric_items:
        vals += raw.to_bytes(_size_of(attr_id), byteorder)

    return b"\x11" + bytes(flags) + bytes(vals)


def _is_writable(attr_id: int) -> bool:
    if attr_id <= WRITABLE_BOOL_MAX:
        return True
    if WRITABLE_U8_RANGE[0] <= attr_id <= WRITABLE_U8_RANGE[1]:
        return True
    return WRITABLE_U16_RANGE[0] <= attr_id <= WRITABLE_U16_RANGE[1]


# ---------------------------------------------------------------- 发现


def local_broadcast_targets() -> list[str]:
    """本机各网段的定向广播地址。

    Windows 上把 UDP 发往 255.255.255.255 常常出不去（多网卡时尤其明显），
    而定向广播（如 192.168.3.255）稳定可用，所以这里按本机地址推算。
    前缀长度拿不到，按 /24 估（家用网络几乎都是 /24），另补 /16 边界兜底。
    """
    import socket

    hosts: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            hosts.add(info[4][0])
    except OSError:
        pass
    # 默认路由出口地址（不会真的发包）
    for probe in ("8.8.8.8", "114.114.114.114"):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((probe, 53))
            hosts.add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            sock.close()

    targets: list[str] = []
    for host in hosts:
        parts = host.split(".")
        if len(parts) != 4 or host.startswith("127.") or host.startswith("169.254."):
            continue
        targets.append(".".join(parts[:3] + ["255"]))
        targets.append(".".join(parts[:2] + ["255", "255"]))
    # 去重且保持顺序
    return list(dict.fromkeys(targets))


async def async_discover(timeout: float = 3.0, extra_targets: Iterable[str] = ()) -> list[dict[str, Any]]:
    """UDP 广播发现局域网内的机智云设备。

    返回 [{host, did, mac, product_key, gagent_version, remote}]
    """
    loop = asyncio.get_running_loop()
    found: dict[str, dict[str, Any]] = {}
    done = loop.create_future()

    class _Proto(asyncio.DatagramProtocol):
        def datagram_received(self, data: bytes, addr) -> None:
            try:
                info = parse_discovery_reply(data)
            except LanError as err:
                _LOGGER.debug("忽略无法解析的发现应答 %s: %s", addr, err)
                return
            info["host"] = addr[0]
            if info["did"] not in found:
                found[info["did"]] = info
                if not done.done():
                    done.set_result(None)

    transport, _proto = await loop.create_datagram_endpoint(
        _Proto, local_addr=("0.0.0.0", 0), allow_broadcast=True
    )
    try:
        packet = build_frame(CMD_DISCOVER_REQ)
        targets = local_broadcast_targets()
        targets.append("255.255.255.255")
        targets.extend(extra_targets)
        for target in targets:
            try:
                transport.sendto(packet, (target, DISCOVERY_PORT))
            except OSError as err:
                _LOGGER.debug("发现广播发送失败 %s: %s", target, err)
        try:
            await asyncio.wait_for(done, timeout)
        except asyncio.TimeoutError:
            pass
        # 再给其它设备一点时间回应
        await asyncio.sleep(0.4)
    finally:
        transport.close()
    return list(found.values())


def parse_discovery_reply(data: bytes) -> dict[str, Any]:
    """解发现应答（0x0004）的 TLV payload。"""
    if len(data) < 8 or data[:4] != MAGIC:
        raise LanError("不是机智云发现应答")
    length = 0
    shift = 0
    pos = 4
    while pos < len(data):
        byte = data[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            break
    body = data[pos:pos + length]
    if len(body) < 3:
        raise LanError("发现应答过短")
    cmd = struct.unpack(">H", body[1:3])[0]
    if cmd != CMD_DISCOVER_ACK:
        raise LanError(f"发现应答 cmd=0x{cmd:04x}")
    payload = body[3:]

    info: dict[str, Any] = {
        "did": "",
        "mac": "",
        "product_key": "",
        "gagent_version": "",
        "remote": "",
    }
    off = 0
    while off + 2 <= len(payload):
        field_len = struct.unpack(">H", payload[off:off + 2])[0]
        value = payload[off + 2:off + 2 + field_len]
        if len(value) < field_len:
            break
        if field_len == 22:
            info["did"] = value.decode("ascii", "ignore")
        elif field_len == 6:
            info["mac"] = ":".join(f"{b:02x}" for b in value)
        elif field_len == 32:
            info["product_key"] = value.decode("ascii", "ignore")
        off += 2 + field_len
    # mcu_attr 之后是 NUL 结尾字符串：远端地址、GAgent 版本
    tail = payload[off:]
    strings = [s for s in tail.split(b"\x00") if s]
    for text in strings:
        decoded = text.decode("ascii", "ignore")
        if ":" in decoded and not info["remote"]:
            info["remote"] = decoded
        elif decoded and not info["gagent_version"] and decoded[0].isdigit():
            info["gagent_version"] = decoded
    if not info["did"]:
        raise LanError("发现应答里没有 DID")
    return info


# ---------------------------------------------------------------- 会话


class LanClient:
    """一条 TCP 12416 会话：取 passcode → 登录 → 读 / 写 / 心跳。"""

    def __init__(
        self,
        host: str,
        port: int = LAN_PORT,
        *,
        byteorder: str = "big",
        heartbeat_interval: float = HEARTBEAT_INTERVAL,
        on_push: Callable[[dict[str, int | float]], None] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.byteorder = byteorder
        self.heartbeat_interval = heartbeat_interval
        self.on_push = on_push

        self.passcode: str = ""
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None
        self._full_fut: asyncio.Future | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._sn = 0
        self._closed = False

    # -------------------------------------------------- 生命周期

    async def async_connect(self, timeout: float = 10.0) -> None:
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), timeout
            )
        except (OSError, asyncio.TimeoutError) as err:
            raise LanError(f"连接 {self.host}:{self.port} 失败: {err!r}") from err

        try:
            await self._async_fetch_passcode(timeout)
            await self._async_login(timeout)
        except Exception:
            await self.async_close()
            raise

        self._closed = False
        self._reader_task = asyncio.create_task(self._async_reader_loop())
        if self.heartbeat_interval > 0:
            self._heartbeat_task = asyncio.create_task(self._async_heartbeat_loop())

    @staticmethod
    def _set_exc(fut: asyncio.Future | None, err: Exception) -> None:
        """给等待中的 future 设置异常，并消费掉，避免无人 await 时 asyncio 报
        "Future exception was never retrieved"（关闭/重连时经常没人等）。"""
        if fut is None or fut.done():
            return
        fut.set_exception(err)
        fut.add_done_callback(lambda f: f.exception() if not f.cancelled() else None)

    async def async_close(self) -> None:
        self._closed = True
        for task in (self._heartbeat_task, self._reader_task):
            if task is not None:
                task.cancel()
        self._heartbeat_task = None
        self._reader_task = None
        for fut in list(self._pending.values()):
            self._set_exc(fut, LanError("连接已关闭"))
        self._pending.clear()
        self._set_exc(self._full_fut, LanError("连接已关闭"))
        self._full_fut = None
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except (OSError, asyncio.TimeoutError):
                pass
        self._reader = self._writer = None

    @property
    def connected(self) -> bool:
        return (
            not self._closed
            and self._writer is not None
            and not self._writer.is_closing()
            and self._reader_task is not None
            and not self._reader_task.done()
        )

    # -------------------------------------------------- 握手

    async def _async_read_frame(self, timeout: float) -> tuple[int, bytes]:
        """读一帧，返回 (cmd, payload)。"""
        assert self._reader is not None
        try:
            head = await asyncio.wait_for(self._reader.readexactly(4), timeout)
            if head != MAGIC:
                raise LanError(f"帧头异常：{head.hex()}")
            length = 0
            shift = 0
            while True:
                byte = await asyncio.wait_for(self._reader.readexactly(1), timeout)
                value = byte[0]
                length |= (value & 0x7F) << shift
                shift += 7
                if not value & 0x80:
                    break
                if shift > 28:
                    raise LanError("长度字段异常")
            body = await asyncio.wait_for(self._reader.readexactly(length), timeout)
        except asyncio.IncompleteReadError as err:
            # 设备在握手/会话中途关闭连接：转成 LanError，避免上层按未知异常处理
            raise LanError(
                f"设备关闭了局域网连接（期望 {err.expected} 字节，实际读到 {len(err.partial)} 字节）"
            ) from err
        if len(body) < 3:
            raise LanError("帧体过短")
        return struct.unpack(">H", body[1:3])[0], body[3:]

    async def _async_fetch_passcode(self, timeout: float) -> None:
        assert self._writer is not None
        self._writer.write(build_frame(CMD_PASSCODE_REQ))
        await self._writer.drain()
        while True:
            cmd, payload = await self._async_read_frame(timeout)
            if cmd == CMD_PASSCODE_ACK:
                if len(payload) < 2:
                    raise LanAuthError("passcode 应答为空")
                size = struct.unpack(">H", payload[:2])[0]
                self.passcode = payload[2:2 + size].decode("ascii", "ignore")
                if not self.passcode:
                    raise LanAuthError("设备未返回 passcode（可能不在可绑定状态）")
                return
            _LOGGER.debug("取 passcode 时收到无关帧 cmd=0x%04x，忽略", cmd)

    async def _async_login(self, timeout: float) -> None:
        assert self._writer is not None
        body = struct.pack(">H", len(self.passcode)) + self.passcode.encode("ascii")
        self._writer.write(build_frame(CMD_LOGIN_REQ, body))
        await self._writer.drain()
        while True:
            cmd, payload = await self._async_read_frame(timeout)
            if cmd == CMD_LOGIN_ACK:
                if payload and payload[0] != 0:
                    raise LanAuthError("passcode 错误，登录被拒绝")
                return
            _LOGGER.debug("登录时收到无关帧 cmd=0x%04x，忽略", cmd)

    # -------------------------------------------------- 后台任务

    async def _async_reader_loop(self) -> None:
        assert self._reader is not None
        while not self._closed:
            try:
                cmd, payload = await self._async_read_frame(120.0)
            except (asyncio.IncompleteReadError, ConnectionError, OSError) as err:
                if not self._closed:
                    _LOGGER.debug("局域网连接中断: %r", err)
                self._fail_all(LanError(f"连接中断: {err!r}"))
                return
            except asyncio.TimeoutError:
                continue
            except LanError as err:
                _LOGGER.debug("读帧失败: %s", err)
                self._fail_all(err)
                return
            try:
                self._dispatch(cmd, payload)
            except Exception:  # noqa: BLE001  解码异常不应打断读循环
                _LOGGER.exception("处理局域网帧 cmd=0x%04x 时出错", cmd)

    def _dispatch(self, cmd: int, payload: bytes) -> None:
        if cmd == CMD_REPORT and payload:
            action = payload[0]
            body = payload[1:]
            if action == ACTION_REPLY:
                fut = self._full_fut
                self._full_fut = None
                if fut is not None and not fut.done():
                    fut.set_result(body)
            elif action == ACTION_PUSH:
                if self.on_push is not None:
                    # 主动上报是增量帧：bool 段为紧凑位流，与全量快照的位图不同。
                    self.on_push(
                        to_attrs(
                            decode_body(body, self.byteorder, BOOL_LAYOUT_PACKED)
                        )
                    )
        elif cmd == CMD_CONTROL_ACK:
            if len(payload) < 4:
                return
            sn = struct.unpack(">I", payload[:4])[0]
            fut = self._pending.pop(sn, None)
            if fut is not None and not fut.done():
                fut.set_result(payload[4:])
        elif cmd == CMD_PONG:
            pass
        else:
            _LOGGER.debug("未处理的帧 cmd=0x%04x len=%d", cmd, len(payload))

    async def _async_heartbeat_loop(self) -> None:
        assert self._writer is not None
        while not self._closed:
            await asyncio.sleep(self.heartbeat_interval)
            try:
                self._writer.write(build_frame(CMD_PING))
                await self._writer.drain()
            except (OSError, ConnectionError) as err:
                _LOGGER.debug("心跳发送失败: %r", err)
                self._fail_all(LanError(f"心跳失败: {err!r}"))
                return

    def _fail_all(self, err: Exception) -> None:
        self._set_exc(self._full_fut, err)
        self._full_fut = None
        for fut in list(self._pending.values()):
            self._set_exc(fut, err)
        self._pending.clear()

    # -------------------------------------------------- 读

    async def async_read_full(self, timeout: float = 12.0) -> dict[int, int]:
        """请求全量快照（0x90/0x12 → 0x91 action 0x13）。"""
        if not self.connected:
            raise LanError("连接未建立")
        assert self._writer is not None
        self._set_exc(self._full_fut, LanError("被新的读取请求取代"))
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._full_fut = fut
        self._writer.write(build_frame(CMD_TRANSMIT, bytes([ACTION_READ_FULL])))
        await self._writer.drain()
        try:
            body = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as err:
            if self._full_fut is fut:
                self._full_fut = None
            raise LanError(f"等待全量状态超时（{timeout:g}s）") from err
        # 全量快照的 bool 段是固定 51 字节位图，与增量上报的紧凑位流不同。
        return decode_body(body, self.byteorder, BOOL_LAYOUT_BITMAP)

    # -------------------------------------------------- 写

    async def async_write(
        self,
        values: dict[str, float | int | bool],
        timeout: float = 8.0,
    ) -> None:
        """下发控制（0x93）。注意：ACK 只代表设备收到，是否生效要回读确认。"""
        if not self.connected:
            raise LanError("连接未建立")
        assert self._writer is not None
        self._sn = (self._sn + 1) & 0xFFFFFFFF
        sn = self._sn
        payload = struct.pack(">I", sn) + build_control_payload(values, self.byteorder)
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._pending[sn] = fut
        self._writer.write(build_frame(CMD_CONTROL, payload))
        await self._writer.drain()
        try:
            await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as err:
            raise LanError(f"等待控制 ACK 超时（{timeout:g}s）") from err
        finally:
            self._pending.pop(sn, None)

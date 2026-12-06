"""Data coordinator for Zhongguang Gizwits."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import timedelta
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    API_BASE,
    BYTE_TO_HVAC_MODE,
    CONF_ACCOUNT,
    CONF_APP_ID,
    CONF_BYTEORDER,
    CONF_CONNECTION,
    CONF_DID,
    CONF_ENCRYPTED,
    CONF_HOST,
    CONF_LAN_PORT,
    CONF_PASSWORD,
    CONF_PRODUCT_KEY,
    CONF_TOKEN,
    CONNECTION_CLOUD,
    CONNECTION_LOCAL,
    CTRL_TEMPLATE,
    DEFAULT_BYTEORDER,
    DEFAULT_LAN_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    GIZ_AUTH_ERROR_CODES,
    HVAC_MODE_TO_BYTE,
    LOCAL_CONNECT_TIMEOUT,
    LOCAL_HEARTBEAT_INTERVAL,
    LOCAL_MAX_FAILURES,
    LOCAL_READ_TIMEOUT,
    LOCAL_SCAN_INTERVAL,
    LOCAL_WRITE_TIMEOUT,
    OUTES_API,
    OUTES_BAD_CREDENTIAL_CODES,
    OUTES_LOGIN_PATH,
    RELOGIN_COOLDOWN,
    RAW_ATTR_SKIP,
    RUN_REQUEST_BYTE,
    RUN_REQUEST_MASK,
    VERIFIED_PRODUCT_KEYS,
    MUTED_PRODUCT_KEYS,
    NAMED_COLD_SETPOINT_ATTR,
    NAMED_HEAT_SETPOINT_ATTR,
    NAMED_MODE_MAP,
    NAMED_PRODUCT_KEY,
    NAMED_SENSOR_KEYS,
    NAMED_SENSOR_SCALE,
    SETPOINT_OFFSET,
    SETPOINT_RANGE,
)
from .lan_client import LanAuthError, LanClient, LanError, to_attrs

_LOGGER = logging.getLogger(__name__)


def get_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """HA 共享会话，放宽密码套件以兼容机智云的 AES128-SHA（证书照常校验）。"""
    try:
        from homeassistant.util.ssl import SSLCipherList

        return async_get_clientsession(hass, ssl_cipher=SSLCipherList.INSECURE)
    except (ImportError, TypeError):  # 老版本 HA 没有 ssl_cipher 参数
        return async_get_clientsession(hass)


class GizwitsAuthError(Exception):
    """Token 失效。"""


class OutesBadCredentials(Exception):
    """中广登录网关明确拒绝了账号/密码（不可重试）。"""


class OutesLoginError(Exception):
    """登录网关的其他失败（网络、未知业务码），可稍后重试。"""


def normalize_account(raw: str) -> str:
    """手机号统一成 +86XXXXXXXXXXX（App 实际发送的格式）。"""
    s = re.sub(r"[\s-]", "", raw or "")
    if re.fullmatch(r"1\d{10}", s):
        return "+86" + s
    if re.fullmatch(r"861\d{10}", s):
        return "+" + s
    return s


async def outes_login(
    session: aiohttp.ClientSession,
    app_id: str,
    account: str,
    password: str,
    encrypted: bool = False,
) -> str:
    """中广 App 的密码登录，返回机智云 user token。

    encrypted=False：明文手机号+密码（与 ha-bestway 对同款网关的用法一致）；
    encrypted=True：原样提交 App 抓包里已加密的 account/password 十六进制串。
    """
    data: dict[str, Any] = {"account": account, "password": password, "lang": "zh"}
    if encrypted:
        data["encrypt"] = True
    payload = {"appKey": app_id, "data": data, "version": "1.0"}
    headers = {
        "Content-Type": "application/json",
        "X-Gizwits-Application-Id": app_id,
        "version": "1.0",
    }
    try:
        async with session.post(
            f"{OUTES_API}{OUTES_LOGIN_PATH}",
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            text = await resp.text()
            status = resp.status
    except (aiohttp.ClientError, TimeoutError) as err:
        raise OutesLoginError(f"连接中广登录服务器失败: {err!r}") from err
    try:
        body = json.loads(text) if text else {}
    except ValueError:
        body = {}
    code = str(body.get("code", "")) if isinstance(body, dict) else ""
    msg = body.get("message") if isinstance(body, dict) else None
    if code in OUTES_BAD_CREDENTIAL_CODES:
        raise OutesBadCredentials(f"{code} {msg}")
    data_out = body.get("data") if isinstance(body, dict) else None
    token = data_out.get("userToken") if isinstance(data_out, dict) else None
    if status != 200 or code != "200" or not token:
        raise OutesLoginError(f"登录失败 HTTP {status} code={code or '?'} {msg or text[:120]}")
    return str(token)


async def giz_request(
    session: aiohttp.ClientSession,
    method: str,
    path: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
) -> Any:
    """发请求并把机智云的错误码翻译成异常。"""
    async with session.request(
        method,
        f"{API_BASE}{path}",
        headers=headers,
        json=payload,
        timeout=aiohttp.ClientTimeout(total=20),
    ) as resp:
        text = await resp.text()
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            body = {}
        if resp.status == 200:
            return body
        code = body.get("error_code") if isinstance(body, dict) else None
        if resp.status in (401, 403) or code in GIZ_AUTH_ERROR_CODES:
            raise GizwitsAuthError(f"HTTP {resp.status} error_code={code}")
        raise aiohttp.ClientResponseError(
            resp.request_info,
            resp.history,
            status=resp.status,
            message=f"error_code={code} {text[:200]}",
        )


def _i16(h: str, signed: bool = True) -> list[int]:
    b = bytes.fromhex(h)
    return [int.from_bytes(b[i:i + 2], "big", signed=signed) for i in range(0, len(b) - 1, 2)]


class ZGCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the Gizwits cloud and merge incremental attribute reports."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_data: dict[str, Any],
        entry_id: str = "",
        entry: ConfigEntry | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=LOCAL_SCAN_INTERVAL
                if entry_data.get(CONF_CONNECTION) == CONNECTION_LOCAL
                else DEFAULT_SCAN_INTERVAL
            ),
        )
        self.app_id: str = entry_data.get(CONF_APP_ID, "")
        self.token: str = entry_data.get(CONF_TOKEN, "")
        self.did: str = entry_data.get(CONF_DID, "")
        self.product_key: str = entry_data.get(CONF_PRODUCT_KEY, "")
        self.entry = entry
        self.account: str = entry_data.get(CONF_ACCOUNT, "")
        self.password: str = entry_data.get(CONF_PASSWORD, "")
        self.encrypted: bool = bool(entry_data.get(CONF_ENCRYPTED, False))
        # 连接方式：cloud 走机智云 HTTP，local 直连设备局域网端口
        self.connection: str = entry_data.get(CONF_CONNECTION, CONNECTION_CLOUD)
        if self.connection == CONNECTION_LOCAL and not self.product_key:
            # 局域网解码表（lan_client.DP_ATTRS）就是按本机型号写死的，手填 IP 没发现到
            # product_key 时按本型号兜底，否则实体平台会误判成「有 Ctrl_Set 的老型号」。
            self.product_key = NAMED_PRODUCT_KEY
        self.host: str = entry_data.get(CONF_HOST, "")
        self.lan_port: int = int(entry_data.get(CONF_LAN_PORT, DEFAULT_LAN_PORT))
        self.byteorder: str = entry_data.get(CONF_BYTEORDER, DEFAULT_BYTEORDER)
        self._lan: LanClient | None = None
        self._lan_lock = asyncio.Lock()
        self._lan_failures = 0
        self._lan_passcode: str = ""
        self._login_lock = asyncio.Lock()
        self._last_login: float = 0.0
        self.last_login_ok: float | None = None
        self.attrs: dict[str, Any] = {}
        self.online: bool = True
        self._ctrl_hex: str = CTRL_TEMPLATE
        self._ctrl_known = False   # 读到/恢复过设备真实 Ctrl_Set 之前不允许控制
        self._warned_pk = False
        self._poll_count = 0
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry_id or 'default'}")
        self.restored = False
        # 云端是增量上报：某轮没上报的字段用上次已知值兜底，避免实体闪成“未知”。
        self._last_sensor_values: dict[str, float] = {}

    async def async_load_stored(self) -> None:
        data = await self._store.async_load()
        if not data:
            return
        if data.get("attrs"):
            self.attrs.update(data["attrs"])
        if data.get("ctrl_hex"):
            self._ctrl_hex = data["ctrl_hex"]
            self._ctrl_known = True
        if isinstance(data.get("sensor_values"), dict):
            self._last_sensor_values.update(data["sensor_values"])
        self.restored = True
        _LOGGER.debug("已恢复缓存状态: %s", self._ctrl_hex)

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "attrs": self.attrs,
            "ctrl_hex": self._ctrl_hex,
            "sensor_values": self._last_sensor_values,
        }

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "X-Gizwits-Application-Id": self.app_id,
            "X-Gizwits-User-token": self.token,
            "Content-Type": "application/json",
        }

    async def _async_relogin(self, failed_token: str) -> None:
        """token 失效后用保存的账号密码重新登录一次。

        - 加锁：轮询与控制同时撞上 9004 时只登录一次；拿锁后发现 token 已被别人换过就直接返回。
        - 账号/密码错误 → GizwitsAuthError（上层转 reauth），绝不重试，避免锁号。
        - 网络等临时失败 → OutesLoginError；冷却期内不再登录。
        """
        if not (self.account and self.password):
            raise GizwitsAuthError("未保存账号密码，无法自动续期")
        async with self._login_lock:
            if self.token != failed_token:
                return
            now = time.monotonic()
            if self._last_login and now - self._last_login < RELOGIN_COOLDOWN:
                raise OutesLoginError("自动登录冷却中")
            self._last_login = now
            try:
                token = await outes_login(
                    get_session(self.hass),
                    self.app_id,
                    self.account,
                    self.password,
                    self.encrypted,
                )
            except OutesBadCredentials as err:
                raise GizwitsAuthError(f"中广账号或密码被拒绝（{err}）") from err
            self.last_login_ok = time.time()
            if token == self.token:
                # 网关返回同一个 token 却被机智云拒绝 → 再登也没用
                raise GizwitsAuthError("重新登录拿到的仍是失效的 token")
            _LOGGER.info("机智云 token 已通过中广账号自动续期")
            self.token = token
            if self.entry is not None:
                self.hass.config_entries.async_update_entry(
                    self.entry, data={**self.entry.data, CONF_TOKEN: token}
                )

    async def _giz(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        """机智云请求；9004 时自动登录一次并重试。异常：GizwitsAuthError / OutesLoginError / 网络错误。"""
        session = get_session(self.hass)
        used = self.token
        try:
            return await giz_request(session, method, path, self._headers, payload)
        except GizwitsAuthError:
            await self._async_relogin(used)
        return await giz_request(session, method, path, self._headers, payload)

    async def _async_update_data(self) -> dict[str, Any]:
        if self.connection == CONNECTION_LOCAL:
            return await self._async_update_local()
        return await self._async_update_cloud()

    # ---------------------------------------------------------------- 局域网

    @property
    def is_local(self) -> bool:
        return self.connection == CONNECTION_LOCAL

    @property
    def uses_named_fields(self) -> bool:
        """实体该按「命名字段」还是「Ctrl_Set 控制字」来建。

        本地模式解码出来的本来就是命名字段（lan_client 的 DP_ATTRS 直接映射成
        Slv1_ToutAC / Para_HeatSetTemp1 这些名字），所以本地模式必须走命名字段那套，
        与 product_key 是否有值无关——手动填 IP 时发现可能没拿到 product_key。
        """
        if self.is_local:
            return True
        if self.product_key == NAMED_PRODUCT_KEY:
            return True
        attrs = self.attrs or {}
        return any(attr in attrs for _key, _name, attr, _kind, _en in NAMED_SENSOR_KEYS)

    async def async_close(self) -> None:
        """卸载时断开局域网连接。"""
        async with self._lan_lock:
            if self._lan is not None:
                await self._lan.async_close()
                self._lan = None

    def _on_lan_push(self, attrs: dict[str, Any]) -> None:
        """设备主动推送的增量：合并进 attrs 后立即刷新实体。"""
        if not attrs:
            return
        self.attrs.update(attrs)
        data = self._parse()
        data["updated_at"] = time.time()
        self.async_set_updated_data(data)

    async def _async_ensure_lan(self) -> LanClient:
        """拿到一条可用会话，必要时重新握手。"""
        async with self._lan_lock:
            if self._lan is not None and self._lan.connected:
                return self._lan
            if self._lan is not None:
                await self._lan.async_close()
                self._lan = None
            if not self.host:
                raise UpdateFailed("本地模式未配置设备 IP")

            client = LanClient(
                self.host,
                self.lan_port,
                byteorder=self.byteorder,
                heartbeat_interval=LOCAL_HEARTBEAT_INTERVAL,
                on_push=self._on_lan_push,
            )
            try:
                await client.async_connect(LOCAL_CONNECT_TIMEOUT)
            except LanAuthError as err:
                raise UpdateFailed(f"设备拒绝局域网登录（passcode 不匹配）: {err}") from err
            except (LanError, OSError, asyncio.TimeoutError) as err:
                raise UpdateFailed(
                    f"连接设备 {self.host}:{self.lan_port} 失败: {err}"
                ) from err
            _LOGGER.info("已通过局域网连接设备 %s（passcode 已获取）", self.host)
            self._lan = client
            self._lan_failures = 0
            self.online = True
            return client

    async def _async_update_local(self) -> dict[str, Any]:
        try:
            client = await self._async_ensure_lan()
            raw = await client.async_read_full(LOCAL_READ_TIMEOUT)
        except UpdateFailed:
            self.online = False
            raise
        except (LanError, OSError, asyncio.TimeoutError) as err:
            self._lan_failures += 1
            self.online = False
            if self._lan_failures >= LOCAL_MAX_FAILURES:
                # 放弃这条连接，下一轮重新握手（设备重启 / IP 变化时会走到这里）
                async with self._lan_lock:
                    if self._lan is not None:
                        await self._lan.async_close()
                        self._lan = None
                self._lan_failures = 0
                _LOGGER.warning("局域网连续失败，已断开重连: %s", err)
            raise UpdateFailed(f"局域网读取失败: {err}") from err

        self._lan_failures = 0
        self.online = True
        attrs = to_attrs(raw)
        if attrs:
            self.attrs.update(attrs)
            self._store.async_delay_save(self._data_to_save, 30)

        data = self._parse()
        data["updated_at"] = time.time()
        return data

    async def _async_write_local(self, values: dict[str, Any]) -> None:
        """本地模式下发：转成数据点原始值写进控制帧，再回读确认。"""
        client = await self._async_ensure_lan()
        try:
            await client.async_write(values, LOCAL_WRITE_TIMEOUT)
        except (LanError, OSError, asyncio.TimeoutError) as err:
            raise HomeAssistantError(f"局域网控制下发失败: {err}") from err

        _LOGGER.info("局域网下发 %s", values)
        # 设备 ACK 只代表收到，真正是否生效必须回读；这里立刻读一次全量。
        try:
            raw = await client.async_read_full(LOCAL_READ_TIMEOUT)
        except (LanError, OSError, asyncio.TimeoutError) as err:
            _LOGGER.debug("控制后回读失败（下轮轮询会补上）: %s", err)
        else:
            attrs = to_attrs(raw)
            if attrs:
                self.attrs.update(attrs)
                self._store.async_delay_save(self._data_to_save, 5)

        data = self._parse()
        data["updated_at"] = (self.data or {}).get("updated_at")
        self.async_set_updated_data(data)

    # ---------------------------------------------------------------- 云端

    async def _async_update_cloud(self) -> dict[str, Any]:
        try:
            body = await self._giz("GET", f"/app/devdata/{self.did}/latest")
        except GizwitsAuthError as err:
            raise ConfigEntryAuthFailed(
                f"机智云 token 失效（{err}），请在集成页面重新验证（手机号+密码）"
            ) from err
        except OutesLoginError as err:
            raise UpdateFailed(f"token 失效且自动登录暂未成功: {err}") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"连接机智云失败: {err!r}") from err

        new_attrs = body.get("attr") or {}
        if new_attrs:
            self.attrs.update(new_attrs)
        if "Ctrl_Set" in new_attrs:
            self._ctrl_hex = new_attrs["Ctrl_Set"]
            self._ctrl_known = True
        if new_attrs:
            self._store.async_delay_save(self._data_to_save, 30)

        # online 状态查询保持约 1 分钟一次，不随轮询间隔缩短而变频繁
        self._poll_count += 1
        _online_every = max(1, round(60 / DEFAULT_SCAN_INTERVAL))
        if self._poll_count % _online_every == 1:
            try:
                dev = await self._giz("GET", f"/app/devices/{self.did}")
                self.online = bool(dev.get("is_online"))
                pk = dev.get("product_key") or self.product_key
                if (
                    pk
                    and pk not in VERIFIED_PRODUCT_KEYS
                    and pk not in MUTED_PRODUCT_KEYS
                    and not self._warned_pk
                ):
                    self._warned_pk = True
                    _LOGGER.warning(
                        "product_key %s 未经面板对照验证，传感器含义可能不对；"
                        "欢迎把实体的 raw_attrs 和线控器读数提交到 issue", pk
                    )
            except GizwitsAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except (aiohttp.ClientError, TimeoutError, OutesLoginError):
                pass

        data = self._parse()
        data["updated_at"] = body.get("updated_at")
        return data

    def _parse(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "online": self.online,
            "updated_at": None,
            "sensors": {},
            "raw": {k: v for k, v in self.attrs.items() if k not in RAW_ATTR_SKIP},
        }

        # 本机用扁平命名变量上报，没有 Mst_Temp / Slv1_Sensor 打包字段；
        # 原集成基于打包字段的解析与实体（永远未知）已移除。
        # 按 raw_attrs 里的字段名直接取值，含义待线控器面板确认。
        if self.uses_named_fields:
            missing: list[str] = []
            for key, name, attr, _kind, _enabled in NAMED_SENSOR_KEYS:
                val = self.attrs.get(attr)
                if val is None:
                    # 本轮没上报：沿用上次已知值；从未见过就先记入 diagnostics，不显示“未知”。
                    if key in self._last_sensor_values:
                        data["sensors"][key] = {
                            "name": name,
                            "value": self._last_sensor_values[key],
                        }
                    else:
                        missing.append(attr)
                    continue
                try:
                    value = round(float(val) * NAMED_SENSOR_SCALE.get(key, 1), 1)
                except (TypeError, ValueError):
                    missing.append(attr)
                    continue
                self._last_sensor_values[key] = value
                data["sensors"][key] = {"name": name, "value": value}
            if missing:
                _LOGGER.debug(
                    "本轮云端未上报的命名字段(%d): %s", len(missing), ", ".join(missing)
                )
            # 有值后把累积状态落盘，重启后仍能恢复。
            self._store.async_delay_save(self._data_to_save, 30)

            # 排气过热度 = 排气温度 − 排气饱和温度。
            # 本机没有单独的饱和温度字段，但 Slv1_Pd_t 的原始值与面板「排气饱和温度」
            # 同刻对照接近（49.5 vs 50.5），这里用未缩放的原始值近似；仅作参考。
            superheat_key = "pk_discharge_superheat"
            td = self.attrs.get("Slv1_C1_Td")
            pd_raw = self.attrs.get("Slv1_Pd_t")
            superheat = None
            if td is not None and pd_raw is not None:
                try:
                    superheat = round(float(td) - float(pd_raw), 1)
                    self._last_sensor_values[superheat_key] = superheat
                except (TypeError, ValueError):
                    superheat = None
            if superheat is None and superheat_key in self._last_sensor_values:
                superheat = self._last_sensor_values[superheat_key]
            if superheat is not None:
                data["sensors"][superheat_key] = {
                    "name": "1号机 排气过热度",
                    "value": superheat,
                }

        # 压缩机运行位：优先用本机的扁平频率字段（有值），否则用运行位标志。
        freq = self.attrs.get("Slv1_CompRunFreq")
        try:
            data["compressor_running"] = None if freq is None else float(freq) > 0
        except (TypeError, ValueError):
            data["compressor_running"] = None

        bits = self.attrs.get("Slv1_C1_Bit_States")
        data["run_request"] = None
        if bits:
            try:
                b = bytes.fromhex(bits)
                if len(b) > RUN_REQUEST_BYTE:
                    data["run_request"] = bool(b[RUN_REQUEST_BYTE] & RUN_REQUEST_MASK)
            except ValueError:
                pass
            data["slv1_bit_states"] = bits

        # 只有真读到过设备的 Ctrl_Set 才解析；否则 CTRL_TEMPLATE 只是占位长度，
        # 解析出来的是假状态（本地模式/新装机时会出现）。本地模式没有 Ctrl_Set 这个字段。
        if self._ctrl_known and not self.is_local:
            ctrl = self.attrs.get("Ctrl_Set", self._ctrl_hex)
            try:
                raw = bytes.fromhex(ctrl)
                if len(raw) >= 8:
                    data["power"] = raw[0] == 0x05
                    data["mode"] = BYTE_TO_HVAC_MODE.get(raw[3])
                    data["heat_target"] = int.from_bytes(raw[6:8], "big") / 10
                    data["cool_target"] = int.from_bytes(raw[4:6], "big") / 10
                    data["target_temp"] = (
                        data["cool_target"] if data["mode"] == "cool" else data["heat_target"]
                    )
                    data["ctrl_raw"] = ctrl
            except ValueError:
                _LOGGER.warning("无法解析 Ctrl_Set: %s", ctrl)

        # 命名字段机型（含本地模式）：没有 Ctrl_Set，控制状态直接从命名字段取。
        # 云端与局域网返回的字段名一致，所以两种连接方式共用这段逻辑。
        if self.attrs.get("Cmd_Power") is not None:
            try:
                data["power"] = int(self.attrs["Cmd_Power"]) == 1
            except (TypeError, ValueError):
                pass
        if self.attrs.get("Para_Mode") is not None:
            try:
                mode_num = int(self.attrs["Para_Mode"])
            except (TypeError, ValueError):
                mode_num = None
            if mode_num is not None:
                data["mode"] = NAMED_MODE_MAP.get(mode_num)
                data["mode_raw"] = mode_num
        if self.attrs.get(NAMED_HEAT_SETPOINT_ATTR) is not None:
            try:
                data["heat_target"] = float(self.attrs[NAMED_HEAT_SETPOINT_ATTR])
            except (TypeError, ValueError):
                pass
        if self.attrs.get(NAMED_COLD_SETPOINT_ATTR) is not None:
            try:
                data["cool_target"] = float(self.attrs[NAMED_COLD_SETPOINT_ATTR])
            except (TypeError, ValueError):
                pass
        if data.get("mode") is not None:
            data["target_temp"] = (
                data.get("cool_target") if data["mode"] == "cool" else data.get("heat_target")
            )

        return data

    async def async_set_ctrl(
        self,
        *,
        power: bool | None = None,
        mode: str | None = None,
        target_temp: float | None = None,
        heat_target: float | None = None,
        cool_target: float | None = None,
    ) -> None:
        """改 Ctrl_Set 里的指定字段后整体下发。

        heat_target / cool_target 直接写各自的字节，与当前模式无关；
        target_temp 写「当前（或本次设定的）模式」对应的那个设定值。
        """
        if not self._ctrl_known:
            raise HomeAssistantError("还没从云端读到设备当前的控制字（Ctrl_Set），为避免覆盖设备设置暂不下发，请稍后再试")
        raw = bytearray.fromhex(self._ctrl_hex)
        if len(raw) < 16:
            raise HomeAssistantError(f"Ctrl_Set 长度异常（{self._ctrl_hex}），不下发")

        if power is not None:
            raw[0] = 0x05 if power else 0x04
        if mode is not None:
            raw[3] = HVAC_MODE_TO_BYTE[mode]
        setpoints: dict[str, float] = {}
        if target_temp is not None:
            setpoints[BYTE_TO_HVAC_MODE.get(raw[3], "heat")] = target_temp
        if heat_target is not None:
            setpoints["heat"] = heat_target
        if cool_target is not None:
            setpoints["cool"] = cool_target
        for sp_mode, temp in setpoints.items():
            lo, hi = SETPOINT_RANGE[sp_mode]
            if not lo <= float(temp) <= hi:
                raise ServiceValidationError(
                    f"{'制热' if sp_mode == 'heat' else '制冷'}目标水温需在 {lo:g}–{hi:g} °C 之间，收到 {temp}"
                )
            off = SETPOINT_OFFSET[sp_mode]
            raw[off:off + 2] = int(round(float(temp) * 10)).to_bytes(2, "big")

        payload = {"attrs": {"Ctrl_Set": raw.hex()}}
        try:
            await self._giz("POST", f"/app/control/{self.did}", payload)
        except GizwitsAuthError as err:
            self.hass.async_create_task(self.async_request_refresh())
            raise HomeAssistantError("机智云 token 失效且无法自动续期，控制未下发") from err
        except OutesLoginError as err:
            raise HomeAssistantError(f"token 失效，自动登录未成功，控制未下发: {err}") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"控制下发失败: {err!r}") from err

        _LOGGER.info("下发 Ctrl_Set %s → %s", self._ctrl_hex, raw.hex())
        self._ctrl_hex = raw.hex()
        self.attrs["Ctrl_Set"] = raw.hex()
        self._store.async_delay_save(self._data_to_save, 5)
        data = self._parse()
        data["updated_at"] = (self.data or {}).get("updated_at")   # 云端上报时间不因本地下发而清空
        self.async_set_updated_data(data)

    async def async_set_named_attr(self, attr: str, value: int | float) -> None:
        """命名变量型号的控制：直接下发单个 Para_/Cmd_ 字段，不依赖 Ctrl_Set。

        用于本机没有 Ctrl_Set 的型号。值保持调用方类型：温度传 float（40.5），
        模式/开关传 int（1/2、0/1），避免云端把 1.0 误判成非法值。

        局域网模式下改走 0x93 控制帧，字段名 → 数据点 id 的映射在 lan_client 里。
        """
        if self.is_local:
            await self._async_write_local({attr: value})
            return

        payload = {"attrs": {attr: value}}
        try:
            resp = await self._giz("POST", f"/app/control/{self.did}", payload)
        except GizwitsAuthError as err:
            self.hass.async_create_task(self.async_request_refresh())
            raise HomeAssistantError("机智云 token 失效且无法自动续期，控制未下发") from err
        except OutesLoginError as err:
            raise HomeAssistantError(f"token 失效，自动登录未成功，控制未下发: {err}") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"控制下发失败: {err!r}") from err

        # 记录下发与云端响应，便于核对控制是否真被接受（info 级，不污染日志）。
        _LOGGER.info("命名字段下发 %s=%s，云端响应: %s", attr, value, resp)
        self.attrs[attr] = value
        self._store.async_delay_save(self._data_to_save, 5)
        data = self._parse()
        data["updated_at"] = (self.data or {}).get("updated_at")
        self.async_set_updated_data(data)

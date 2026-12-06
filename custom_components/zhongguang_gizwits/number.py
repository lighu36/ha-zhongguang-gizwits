"""目标水温 number 实体。

- 已验证型号（有 Ctrl_Set）：沿用原逻辑，改控制字的制热/制冷字节。
- 本机扁平命名型号（无 Ctrl_Set）：合并成**一个**「目标水温」实体，按当前运行模式
  自动选择字段——制热写 Para_HeatSetTemp1、制冷写 Para_ColdSetTemp1。

0.7.8：统一用 `_attr_mode = NumberMode.SLIDER` 等 `_attr_*` 类属性提供呈现方式
与量程（HA 官方写法），模式变化时更新实例属性并清掉 cached_property 缓存。
同时在 async_added_to_hass 打一条自检日志，把后端真实下发的
mode/min/max/step 报出来，便于确认新代码是否真的生效。
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    NAMED_COLD_SETPOINT_ATTR,
    NAMED_COLD_SETPOINT_RANGE,
    NAMED_COLD_SETPOINT_STEP,
    NAMED_HEAT_SETPOINT_ATTR,
    NAMED_HEAT_SETPOINT_RANGE,
    NAMED_HEAT_SETPOINT_STEP,
    NAMED_MODE_ATTR,
    NAMED_MODE_MAP,
    SETPOINT_RANGE,
    SETPOINT_STEP,
)
from .coordinator import ZGCoordinator
from .entity import ZGControlEntity

_LOGGER = logging.getLogger(__name__)

# 原型号：key, 名称, 模式, 图标
SETPOINTS = [
    ("heat_target", "制热目标水温", "heat", "mdi:water-thermometer"),
    ("cool_target", "制冷目标水温", "cool", "mdi:snowflake-thermometer"),
]

# 模式 → (字段名, 量程, 步长)
NAMED_SETPOINT_BY_MODE = {
    "heat": (
        NAMED_HEAT_SETPOINT_ATTR,
        NAMED_HEAT_SETPOINT_RANGE,
        NAMED_HEAT_SETPOINT_STEP,
    ),
    "cool": (
        NAMED_COLD_SETPOINT_ATTR,
        NAMED_COLD_SETPOINT_RANGE,
        NAMED_COLD_SETPOINT_STEP,
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.uses_named_fields:
        # 本机没有 Ctrl_Set，用单个合并实体按模式线性调节目标水温。
        async_add_entities([ZGNamedSetpoint(coordinator, entry)])
    else:
        async_add_entities(ZGSetpoint(coordinator, entry, *s) for s in SETPOINTS)


class ZGSetpoint(ZGControlEntity, NumberEntity):
    """原型号：通过 Ctrl_Set 设定水温。"""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = SETPOINT_STEP
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, entry, key, name, mode, icon) -> None:
        super().__init__(coordinator, entry, key, name)
        self._key = key
        self._sp_mode = mode
        self._attr_icon = icon
        self._attr_native_min_value, self._attr_native_max_value = SETPOINT_RANGE[mode]

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.get(self._key)

    @property
    def extra_state_attributes(self) -> dict:
        attrs = {
            "active": self.coordinator.data.get("mode") == self._sp_mode,
            "control_point": "出水或回水，取决于线控器「控制方式」参数",
        }
        if self._sp_mode == "cool":
            attrs["note"] = "制冷设定值的字节位置是推断的，入夏切制冷时再确认"
        return attrs

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_ctrl(**{self._key: value})


class ZGNamedSetpoint(ZGControlEntity, NumberEntity):
    """本机：合并的「目标水温」，滑块式线性调节，上下限随运行模式切换。

    制热 → Para_HeatSetTemp1（限位 22–55 °C）
    制冷 → Para_ColdSetTemp1（限位 10–30 °C）
    步长 0.5 °C。模式由「运行模式」select 控制，本实体只负责调温，不擅自切模式。

    呈现方式与量程必须用 `_attr_*` 类属性：HA 的 NumberEntity 内部按
    `_attr_mode` / `_attr_native_min_value` 等名字做能力值缓存，写成同名
    property 会被绕过、退回基类默认值（mode=AUTO → 前端渲染成文本框）。
    所以这里用类属性给初值，模式变化时在 `_handle_coordinator_update`
    里重设实例属性，并靠 `async_write_ha_state` 把新能力值推给前端。
    """

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:water-thermometer"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "named_setpoint", "目标水温")
        self._applied_mode: str | None = None
        self._apply_mode_limits()

    # -------------------------------------------------- 当前模式

    @property
    def _mode_key(self) -> str:
        """当前运行模式（heat / cool）；模式读不到时按制热处理。"""
        val = self.coordinator.attrs.get(NAMED_MODE_ATTR)
        try:
            mode_key = NAMED_MODE_MAP.get(int(val)) if val is not None else None
        except (TypeError, ValueError):
            mode_key = None
        return mode_key or "heat"

    @property
    def _setpoint_attr(self) -> str:
        return NAMED_SETPOINT_BY_MODE[self._mode_key][0]

    # -------------------------------------------------- 量程（实例属性）

    # HA 把 mode/native_min_value/native_max_value/native_step 登记为 cached_property
    # （见 number/entity.py 的 CACHED_PROPERTIES_WITH_ATTR_），读取时会缓存结果。
    # 所以：1) 只能用 _attr_* 提供值，同名 property 会被框架绕过；
    #      2) 改完 _attr_* 必须清掉缓存，否则切模式后滑块还是旧量程。
    _CACHED_CAPS = (
        "mode",
        "native_min_value",
        "native_max_value",
        "native_step",
        "device_class",
        "native_unit_of_measurement",
    )

    def _apply_mode_limits(self) -> bool:
        """把当前模式的量程/步长/图标写进能力属性；返回是否发生变化。"""
        mode_key = self._mode_key
        if mode_key == self._applied_mode:
            return False
        _attr, (lo, hi), step = NAMED_SETPOINT_BY_MODE[mode_key]
        self._attr_mode = NumberMode.SLIDER
        self._attr_native_min_value = float(lo)
        self._attr_native_max_value = float(hi)
        self._attr_native_step = float(step)
        self._attr_icon = (
            "mdi:water-thermometer" if mode_key == "heat" else "mdi:snowflake-thermometer"
        )
        self._applied_mode = mode_key
        # 上面的 _attr_* 赋值本身就会触发 CachedProperties 的 setter 去清缓存
        # （见 helpers/entity.py 的 _attr_setter）。这里再显式 pop 一次做双保险，
        # 以防某些版本没有该机制。
        for name in self._CACHED_CAPS:
            self.__dict__.pop(name, None)
        return True

    def _handle_coordinator_update(self) -> None:
        # 模式切换后必须刷新能力值，否则滑块上下限还停在旧模式的量程。
        self._apply_mode_limits()
        super()._handle_coordinator_update()

    async def async_added_to_hass(self) -> None:
        # 首次加入时再对齐一次，避免 __init__ 早于 coordinator 首轮数据。
        self._apply_mode_limits()
        await super().async_added_to_hass()
        # 关键自检：把后端真正交给前端的呈现方式写进日志。
        # 前端只有拿到 mode=slider 才会渲染成滑块；若这里是 auto/box，
        # 说明代码没生效（文件没替换 / 没重启 HA）。
        _LOGGER.warning(
            "目标水温实体自检: mode=%s min=%s max=%s step=%s "
            "(期望 mode=slider；若为 auto 说明新代码未生效)",
            self.mode,
            self.native_min_value,
            self.native_max_value,
            self.native_step,
        )

    # -------------------------------------------------- 读 / 写

    @property
    def native_value(self) -> float | None:
        val = self.coordinator.attrs.get(self._setpoint_attr)
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lo, hi = NAMED_SETPOINT_BY_MODE[self._mode_key][1]
        return {
            "setpoint_mode": self._mode_key,
            "raw_field": self._setpoint_attr,
            "raw_value": self.coordinator.attrs.get(self._setpoint_attr),
            "limit_min": lo,
            "limit_max": hi,
            # 诊断用：后端实际交给前端的呈现方式，必须是 slider 才会渲染成滑块。
            "ui_mode": str(self.mode),
            "heat_setpoint": self.coordinator.attrs.get(NAMED_HEAT_SETPOINT_ATTR),
            "cool_setpoint": self.coordinator.attrs.get(NAMED_COLD_SETPOINT_ATTR),
            "note": (
                "滑块线性 0.5 °C 步进；制热限位 22–55，制冷限位 10–30。"
                "超出当前模式限位的写入会被夹到边界。"
            ),
        }

    async def async_set_native_value(self, value: float) -> None:
        attr = self._setpoint_attr
        lo, hi = NAMED_SETPOINT_BY_MODE[self._mode_key][1]
        step = NAMED_SETPOINT_BY_MODE[self._mode_key][2]
        # 夹到当前模式的限位内，避免把制冷值写进制热字段
        value = max(lo, min(hi, float(value)))
        # 按步长对齐，避免下发 40.3 这类设备不认的值
        value = round(round((value - lo) / step) * step + lo, 1)
        await self.coordinator.async_set_named_attr(attr, value)

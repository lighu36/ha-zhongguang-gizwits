"""目标水温 number 实体。

- 已验证型号（有 Ctrl_Set）：沿用原逻辑，改控制字的制热/制冷字节。
- 本机扁平命名型号（无 Ctrl_Set）：直连命名字段，制热走 Para_HeatSetTemp1、
  制冷走 Para_ColdSetTemp1，都不依赖 Ctrl_Set。
"""
from __future__ import annotations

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
    NAMED_PRODUCT_KEY,
    SETPOINT_RANGE,
    SETPOINT_STEP,
)
from .coordinator import ZGCoordinator
from .entity import ZGControlEntity

# 原型号：key, 名称, 模式, 图标
SETPOINTS = [
    ("heat_target", "制热目标水温", "heat", "mdi:water-thermometer"),
    ("cool_target", "制冷目标水温", "cool", "mdi:snowflake-thermometer"),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.product_key == NAMED_PRODUCT_KEY:
        # 本机没有 Ctrl_Set，原设定值实体改不动；只生成直连命名字段的实体。
        async_add_entities([
            ZGNamedHeatSetpoint(coordinator, entry),
            ZGNamedCoolSetpoint(coordinator, entry),
        ])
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


class ZGNamedHeatSetpoint(ZGControlEntity, NumberEntity):
    """本机：直连 Para_HeatSetTemp，不依赖 Ctrl_Set。"""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = NAMED_HEAT_SETPOINT_STEP
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:water-thermometer"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "named_heat_setpoint", "制热目标水温(直控)")
        self._attr_native_min_value, self._attr_native_max_value = NAMED_HEAT_SETPOINT_RANGE

    @property
    def native_value(self) -> float | None:
        val = self.coordinator.attrs.get(NAMED_HEAT_SETPOINT_ATTR)
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "raw_field": NAMED_HEAT_SETPOINT_ATTR,
            "raw_value": self.coordinator.attrs.get(NAMED_HEAT_SETPOINT_ATTR),
            "note": "直连 Para_HeatSetTemp1（官方 App 已验证可写）；下发后请对照线控器确认是否已生效",
        }

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_named_attr(NAMED_HEAT_SETPOINT_ATTR, float(value))


class ZGNamedCoolSetpoint(ZGControlEntity, NumberEntity):
    """本机：直连 Para_ColdSetTemp1，不依赖 Ctrl_Set。"""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = NAMED_COLD_SETPOINT_STEP
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:snowflake-thermometer"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "named_cold_setpoint", "制冷目标水温(直控)")
        self._attr_native_min_value, self._attr_native_max_value = NAMED_COLD_SETPOINT_RANGE

    @property
    def native_value(self) -> float | None:
        val = self.coordinator.attrs.get(NAMED_COLD_SETPOINT_ATTR)
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "raw_field": NAMED_COLD_SETPOINT_ATTR,
            "raw_value": self.coordinator.attrs.get(NAMED_COLD_SETPOINT_ATTR),
            "note": "直连 Para_ColdSetTemp1；下发后请对照线控器确认是否已生效",
        }

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_named_attr(NAMED_COLD_SETPOINT_ATTR, float(value))

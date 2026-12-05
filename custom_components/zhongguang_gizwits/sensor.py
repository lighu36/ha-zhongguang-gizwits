"""Sensor platform for Zhongguang Gizwits."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPressure,
    UnitOfFrequency,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    NAMED_PRODUCT_KEY,
    NAMED_SENSOR_KEYS,
    NAMED_SENSOR_SCALE,
)
from .coordinator import ZGCoordinator
from .entity import device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    # 扁平命名变量型号：按 raw_attrs 字段名生成实体，名称/单位待面板确认。
    # 旧集成的打包字段（Mst_Temp/Slv1_Sensor 等）本机不上报，已移除对应实体。
    if coordinator.product_key == NAMED_PRODUCT_KEY or any(
        attr in (coordinator.attrs or {}) for _key, _name, attr, _kind, _enabled in NAMED_SENSOR_KEYS
    ):
        entities += [
            ZGSensor(coordinator, entry, key, name, kind, enabled)
            for key, name, _attr, kind, enabled in NAMED_SENSOR_KEYS
        ]
        # 派生实体：排气过热度 = 排气温度 − 排气饱和温度（近似）
        entities.append(
            ZGSensor(
                coordinator,
                entry,
                "pk_discharge_superheat",
                "1号机 排气过热度",
                "delta",
                True,
            )
        )
    async_add_entities(entities)


class ZGSensor(CoordinatorEntity[ZGCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: ZGCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        kind: str,
        enabled: bool,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = device_info(coordinator)
        self._attr_entity_registry_enabled_default = enabled
        if kind == "temp":
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
        elif kind == "delta":
            # 温差用 °C 显示，与线控器面板读数一致
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_icon = "mdi:thermometer-plus"
        elif kind == "pressure":
            self._attr_device_class = SensorDeviceClass.PRESSURE
            self._attr_native_unit_of_measurement = UnitOfPressure.BAR
            self._attr_suggested_display_precision = 1
        elif kind == "freq":
            self._attr_device_class = SensorDeviceClass.FREQUENCY
            self._attr_native_unit_of_measurement = UnitOfFrequency.HERTZ
        elif kind == "volt":
            self._attr_device_class = SensorDeviceClass.VOLTAGE
            self._attr_native_unit_of_measurement = UnitOfElectricPotential.VOLT
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        elif kind == "current":
            self._attr_device_class = SensorDeviceClass.CURRENT
            self._attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
            self._attr_suggested_display_precision = 1
        elif kind == "fan":
            self._attr_icon = "mdi:fan"   # 风机转速单位未确认，先不标单位
        else:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        if not super().available or not self.coordinator.data.get("online"):
            return False
        data = self.coordinator.data or {}
        item = (data.get("sensors") or {}).get(self._key)
        if item and item.get("value") is not None:
            return True
        attr = self._source_field()
        val = self.coordinator.attrs.get(attr) if attr else None
        if val is None:
            val = (data.get("raw") or {}).get(attr)
        return val is not None

    def _source_field(self) -> str | None:
        if self._key == "pk_discharge_superheat":
            return "Slv1_C1_Td - Slv1_Pd_t(原始)"
        for key, _name, attr, _kind, _enabled in NAMED_SENSOR_KEYS:
            if key == self._key:
                return attr
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """诊断用：显示实体绑定的原始字段和当前原始值。"""
        attr = self._source_field()
        data = self.coordinator.data or {}
        raw = data.get("raw") or {}
        val = self.coordinator.attrs.get(attr) if attr else None
        if val is None:
            val = raw.get(attr)
        return {
            "raw_field": attr,
            "raw_value": val,
            "parsed": (data.get("sensors") or {}).get(self._key, {}).get("value"),
        }

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data or {}
        item = (data.get("sensors") or {}).get(self._key)
        if item and item.get("value") is not None:
            return item["value"]
        # 多级兜底：解析结果 → coordinator.attrs → data["raw"]，任一处有值就用。
        attr = self._source_field()
        if not attr:
            return None
        val = self.coordinator.attrs.get(attr)
        if val is None:
            val = (data.get("raw") or {}).get(attr)
        if val is None:
            return None
        try:
            return round(float(val) * NAMED_SENSOR_SCALE.get(self._key, 1), 1)
        except (TypeError, ValueError):
            return None

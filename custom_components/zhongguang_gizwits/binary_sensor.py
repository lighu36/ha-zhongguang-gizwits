"""Binary sensors for Zhongguang Gizwits."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    NAMED_BINARY_SENSORS,
    NAMED_PRODUCT_KEY,
)
from .coordinator import ZGCoordinator
from .entity import device_info

# 已验证型号（有 Ctrl_Set）的通用布尔实体
BINARY = [
    ("compressor_running", "压缩机运行", "compressor_running", BinarySensorDeviceClass.RUNNING, None),
    ("run_request", "压缩机运行位", "run_request", BinarySensorDeviceClass.RUNNING, None),
    ("cloud_online", "云端在线", "online", BinarySensorDeviceClass.CONNECTIVITY, EntityCategory.DIAGNOSTIC),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.product_key == NAMED_PRODUCT_KEY:
        # 本机：补回云端在线，同时按 raw_attrs 命名字段生成第3页开关实体
        entities: list[BinarySensorEntity] = [
            ZGBinary(
                coordinator,
                entry,
                "cloud_online",
                "云端在线",
                "online",
                BinarySensorDeviceClass.CONNECTIVITY,
                EntityCategory.DIAGNOSTIC,
            )
        ]
        entities += [
            ZGNamedBinary(coordinator, entry, key, name, field, rule, icon)
            for key, name, field, rule, icon in NAMED_BINARY_SENSORS
        ]
        async_add_entities(entities)
    else:
        async_add_entities(ZGBinary(coordinator, entry, *b) for b in BINARY)


class ZGBinary(CoordinatorEntity[ZGCoordinator], BinarySensorEntity):
    """已验证型号：沿用原通用布尔实体。"""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key, name, field, dclass, category) -> None:
        super().__init__(coordinator)
        self._field = field
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_class = dclass
        self._attr_entity_category = category
        self._attr_device_info = device_info(coordinator)

    @property
    def available(self) -> bool:
        if self._field == "online":
            return super().available
        return super().available and bool(self.coordinator.data.get("online"))

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get(self._field)


class ZGNamedBinary(CoordinatorEntity[ZGCoordinator], BinarySensorEntity):
    """本机：直连 raw_attrs 命名字段的开关状态。"""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key, name, field, rule, icon) -> None:
        super().__init__(coordinator)
        self._field = field
        self._rule = rule
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_icon = icon
        self._attr_device_info = device_info(coordinator)

    @property
    def _raw_value(self):
        val = self.coordinator.attrs.get(self._field)
        if val is None:
            val = (self.coordinator.data or {}).get("raw", {}).get(self._field)
        return val

    @property
    def available(self) -> bool:
        # 云端没有这个原始字段时显示“不可用”，而不是误导性的“未知”
        return (
            super().available
            and bool(self.coordinator.data.get("online"))
            and self._raw_value is not None
        )

    @property
    def is_on(self) -> bool | None:
        val = self._raw_value
        if val is None:
            return None
        try:
            num = float(val)
        except (TypeError, ValueError):
            return None
        if self._rule == "one":
            return num == 1
        if self._rule == "nz":
            return num != 0
        if self._rule == "z":
            return num == 0
        if self._rule == "gt0":
            return num > 0
        return None

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "raw_field": self._field,
            "raw_value": self._raw_value,
        }

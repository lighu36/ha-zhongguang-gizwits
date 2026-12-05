"""外机开关。

- 已验证型号（有 Ctrl_Set）：改控制字 [0] 字节。
- 本机扁平命名型号（无 Ctrl_Set）：直连 Cmd_Power（1=开 / 0=关），走命名字段下发。
  复用 key="power"，让原「外机开关」实体直接可读可控，不产生重复实体。
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAMED_POWER_ATTR, NAMED_PRODUCT_KEY
from .coordinator import ZGCoordinator
from .entity import ZGControlEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.product_key == NAMED_PRODUCT_KEY:
        async_add_entities([ZGNamedPowerSwitch(coordinator, entry, "power", "外机开关")])
    else:
        async_add_entities([ZGPowerSwitch(coordinator, entry, "power", "外机开关")])


class ZGPowerSwitch(ZGControlEntity, SwitchEntity):
    """原型号：通过 Ctrl_Set 开关机。"""

    _attr_icon = "mdi:heat-pump"
    _unrecorded_attributes = frozenset({"raw_attrs"})

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get("power")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        return {
            "ctrl_raw": data.get("ctrl_raw"),
            "slv1_bit_states": data.get("slv1_bit_states"),
            "cloud_updated_at": data.get("updated_at"),
            "raw_attrs": data.get("raw"),
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_ctrl(power=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_ctrl(power=False)


class ZGNamedPowerSwitch(ZGControlEntity, SwitchEntity):
    """本机：直连 Cmd_Power，不依赖 Ctrl_Set。"""

    _attr_icon = "mdi:heat-pump"
    _unrecorded_attributes = frozenset({"raw_attrs"})

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.attrs.get(NAMED_POWER_ATTR)
        if val is None:
            return None
        try:
            return int(val) == 1
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "raw_field": NAMED_POWER_ATTR,
            "raw_value": self.coordinator.attrs.get(NAMED_POWER_ATTR),
            "cloud_updated_at": self.coordinator.data.get("updated_at"),
            "raw_attrs": (self.coordinator.data or {}).get("raw"),
            "note": "1=开机 / 0=关机；官方 App 对照确认",
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_named_attr(NAMED_POWER_ATTR, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_named_attr(NAMED_POWER_ATTR, 0)

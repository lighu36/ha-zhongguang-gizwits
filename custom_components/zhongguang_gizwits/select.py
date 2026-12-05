"""运行模式：制热 / 制冷。

- 已验证型号（有 Ctrl_Set）：改控制字 [3] 字节。
- 本机扁平命名型号（无 Ctrl_Set）：直连 Para_Mode（1=制冷 / 2=制热），走命名字段下发。
  复用 key="mode"，让原「运行模式」实体直接可控，不产生重复实体。
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAMED_MODE_ATTR, NAMED_MODE_MAP, NAMED_PRODUCT_KEY
from .coordinator import ZGCoordinator
from .entity import ZGControlEntity

MODE_LABELS = {"heat": "制热", "cool": "制冷"}
LABEL_TO_MODE = {v: k for k, v in MODE_LABELS.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: ZGCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.product_key == NAMED_PRODUCT_KEY:
        async_add_entities([ZGNamedModeSelect(coordinator, entry, "mode", "运行模式")])
    else:
        async_add_entities([ZGModeSelect(coordinator, entry, "mode", "运行模式")])


class ZGModeSelect(ZGControlEntity, SelectEntity):
    """原型号：通过 Ctrl_Set 改模式。"""

    _attr_icon = "mdi:sun-snowflake-variant"
    _attr_options = list(MODE_LABELS.values())

    @property
    def current_option(self) -> str | None:
        return MODE_LABELS.get(self.coordinator.data.get("mode"))

    async def async_select_option(self, option: str) -> None:
        # 只改模式字节，不顺带开机；开关机用「外机开关」
        await self.coordinator.async_set_ctrl(mode=LABEL_TO_MODE[option])


class ZGNamedModeSelect(ZGControlEntity, SelectEntity):
    """本机：直连 Para_Mode，不依赖 Ctrl_Set。"""

    _attr_icon = "mdi:sun-snowflake-variant"
    _attr_options = list(MODE_LABELS.values())

    @property
    def current_option(self) -> str | None:
        val = self.coordinator.attrs.get(NAMED_MODE_ATTR)
        if val is None:
            return None
        try:
            mode_num = int(val)
        except (TypeError, ValueError):
            return None
        mode_key = NAMED_MODE_MAP.get(mode_num)
        return MODE_LABELS.get(mode_key)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        val = self.coordinator.attrs.get(NAMED_MODE_ATTR)
        try:
            mode_key = NAMED_MODE_MAP.get(int(val)) if val is not None else None
        except (TypeError, ValueError):
            mode_key = None
        return {
            "raw_field": NAMED_MODE_ATTR,
            "raw_value": val,
            "mode_key": mode_key,
            "note": "1=制冷 / 2=制热；官方 App 对照确认",
        }

    async def async_select_option(self, option: str) -> None:
        mode_key = LABEL_TO_MODE[option]
        # HTTP 请求体里下发整数（1/2），与官方 App 写入 raw_attrs 的值一致。
        rev_map = {v: k for k, v in NAMED_MODE_MAP.items()}
        await self.coordinator.async_set_named_attr(NAMED_MODE_ATTR, rev_map[mode_key])

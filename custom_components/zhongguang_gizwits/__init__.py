"""Setup for Zhongguang Gizwits integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .coordinator import ZGCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


def _remove_legacy_climate(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """v0.5.0 起不再提供 climate（空调式温控盘不适合设定水温），清掉旧注册项。"""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id("climate", DOMAIN, f"{entry.entry_id}_climate")
    if entity_id:
        _LOGGER.info("移除旧的 climate 实体 %s，改用 number/select/switch", entity_id)
        reg.async_remove(entity_id)


# 命名字段模式（含本地直连）下不该存在的旧实体 key：Ctrl_Set 型号用的实体，
# 以及 0.7.2 起合并掉的「制热目标水温(直控)」「制冷目标水温(直控)」。
LEGACY_NAMED_KEYS = {
    "number": (
        "heat_target",
        "cool_target",
        "named_heat_setpoint",
        "named_cold_setpoint",
    ),
    "binary_sensor": ("compressor_running", "run_request"),
}


def _remove_legacy_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """命名字段模式下清掉 Ctrl_Set 型号遗留的实体注册项，避免出现不可用的僵尸实体。"""
    reg = er.async_get(hass)
    for domain, keys in LEGACY_NAMED_KEYS.items():
        for key in keys:
            entity_id = reg.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
            if entity_id:
                _LOGGER.info("移除不适用的旧实体 %s", entity_id)
                reg.async_remove(entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    _remove_legacy_climate(hass, entry)
    coordinator = ZGCoordinator(hass, dict(entry.data), entry.entry_id, entry)
    await coordinator.async_load_stored()
    await coordinator.async_config_entry_first_refresh()
    if coordinator.uses_named_fields:
        _remove_legacy_entities(hass, entry)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: ZGCoordinator | None = hass.data[DOMAIN].pop(entry.entry_id, None)
        if coordinator is not None:
            await coordinator.async_close()
    return unload_ok

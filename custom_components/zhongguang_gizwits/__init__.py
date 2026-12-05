"""Setup for Zhongguang Gizwits integration."""
from __future__ import annotations

import logging
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryDisabler

from .const import (
    DOMAIN,
    PACKED_LEGACY_KEYS,
    SCATTER_SENSOR_KEYS,
    SCATTER_SUPERHEAT_KEYS,
)
from .coordinator import ZGCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

# 散字段机型的从机实体以 _sN 结尾（N=2..8）。打包机型的是 slv1_s14 这类，
# 用两位数不匹配，避免误删。
_SLAVE_SUFFIX = re.compile(r"_s([2-8])$")


def _remove_legacy_climate(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """v0.5.0 起不再提供 climate（空调式温控盘不适合设定水温），清掉旧注册项。"""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id("climate", DOMAIN, f"{entry.entry_id}_climate")
    if entity_id:
        _LOGGER.info("移除旧的 climate 实体 %s，改用 number/select/switch", entity_id)
        reg.async_remove(entity_id)


def _cleanup_scatter_legacy_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: ZGCoordinator
) -> None:
    """散字段机型：清掉两类历史实体注册项。

    1. 打包 hex 机型遗留的 key（新机型不再供数，留着只会一直「不可用」）；
    2. 未接入从机的实体（unique_id 以 _sN 结尾且 N 不在 active_slaves 内）。
    """
    if not coordinator.is_scatter:
        return
    reg = er.async_get(hass)
    prefix = f"{entry.entry_id}_"
    active = coordinator.active_slaves
    removed = 0
    for entity_entry in er.async_entries_for_config_entry(reg, entry.entry_id):
        uid = entity_entry.unique_id
        if not uid.startswith(prefix):
            continue
        key = uid[len(prefix):]
        if key in PACKED_LEGACY_KEYS:
            reason = "打包机型遗留"
        else:
            match = _SLAVE_SUFFIX.search(key)
            if not match or int(match.group(1)) in active:
                continue
            reason = "未接入从机"
        _LOGGER.info("移除%s实体 %s（%s）", reason, entity_entry.entity_id, key)
        reg.async_remove(entity_entry.entity_id)
        removed += 1
    if removed:
        _LOGGER.info("散字段机型：共清理 %d 个历史实体", removed)


def _reenable_scatter_sensors(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: ZGCoordinator
) -> None:
    """把早期适配版默认禁用、现已改为默认启用的传感器从注册表主动解禁。

    只改模板默认值不会解禁已注册实体——实体一旦被标成 disabled_by=integration，
    后续加载不会自动恢复，需要在这里显式清掉。
    """
    if not coordinator.is_scatter:
        return
    wanted = SCATTER_SENSOR_KEYS | {key for key, *_ in SCATTER_SUPERHEAT_KEYS}
    reg = er.async_get(hass)
    prefix = f"{entry.entry_id}_"
    enabled = 0
    for entity_entry in er.async_entries_for_config_entry(reg, entry.entry_id):
        if entity_entry.disabled_by is not RegistryEntryDisabler.INTEGRATION:
            continue
        uid = entity_entry.unique_id
        if not uid.startswith(prefix):
            continue
        if uid[len(prefix):] not in wanted:
            continue
        _LOGGER.info("解禁传感器实体 %s", entity_entry.entity_id)
        reg.async_update_entity(entity_entry.entity_id, disabled_by=None)
        enabled += 1
    if enabled:
        _LOGGER.info("散字段机型：共解禁 %d 个传感器实体", enabled)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    _remove_legacy_climate(hass, entry)
    coordinator = ZGCoordinator(hass, dict(entry.data), entry.entry_id, entry)
    await coordinator.async_load_stored()
    await coordinator.async_config_entry_first_refresh()

    # 首次刷新后 active_slaves 已确定，再做实体注册表清理/解禁，避免建了又删
    _cleanup_scatter_legacy_entities(hass, entry, coordinator)
    _reenable_scatter_sensors(hass, entry, coordinator)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok

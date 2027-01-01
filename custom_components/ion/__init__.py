"""The iON integration: the iON Circuits relay and the HANblue® meter reader, on the local network."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from ion_lan import (
    AsyncHANblue,
    AsyncSmartRelay,
    AuthenticationError,
    Group,
    HANblueInfo,
    IonLanError,
    RelayInfo,
    TLSError,
)

from .client import async_create_client
from .const import CONF_DEVICE_TYPE, DEVICE_RELAY, DOMAIN
from .coordinator import HANblueCoordinator, RelayCoordinator, async_follow_events

# Every group id, "group1" to "group4": the first part of a group entity's key.
_GROUP_IDS = frozenset(group.value for group in Group)

RELAY_PLATFORMS = [
    Platform.BINARY_SENSOR, Platform.BUTTON, Platform.EVENT, Platform.SELECT, Platform.SENSOR, Platform.SWITCH,
]
HANBLUE_PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


@dataclass
class IonData:
    """What a config entry holds while it is loaded."""

    client: AsyncSmartRelay | AsyncHANblue
    coordinator: RelayCoordinator | HANblueCoordinator
    events: asyncio.Task[None] | None = None  # the task that follows a relay's events


type IonConfigEntry = ConfigEntry[IonData]


def _platforms(entry: ConfigEntry) -> list[Platform]:
    return RELAY_PLATFORMS if entry.data[CONF_DEVICE_TYPE] == DEVICE_RELAY else HANBLUE_PLATFORMS


async def async_setup_entry(hass: HomeAssistant, entry: IonConfigEntry) -> bool:
    """Set up a device from a config entry."""
    try:
        client = await async_create_client(hass, entry.data)
    except (TLSError, ValueError, TypeError) as exc:
        # Settings that can't work until the user changes them.
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key="bad_settings", translation_placeholders={"error": str(exc)}
        ) from exc
    try:
        coordinator: RelayCoordinator | HANblueCoordinator
        if isinstance(client, AsyncSmartRelay):
            coordinator = RelayCoordinator(hass, entry, client, await _async_info(client))
        else:
            coordinator = HANblueCoordinator(hass, entry, client, await _async_info(client))
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await client.aclose()
        raise
    entry.runtime_data = IonData(client=client, coordinator=coordinator)
    if isinstance(coordinator, RelayCoordinator):
        _async_remove_gone_groups(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    if isinstance(client, AsyncSmartRelay):
        # Once the event entities listen: events from now on, none from before.
        entry.runtime_data.events = entry.async_create_background_task(
            hass, async_follow_events(hass, entry.entry_id, client), f"{DOMAIN} events of {entry.title}"
        )
    return True


@callback
def _async_remove_gone_groups(hass: HomeAssistant, entry: ConfigEntry, coordinator: RelayCoordinator) -> None:
    """Remove the entities of relay groups that no longer exist, after an installer regrouped the
    channels. A group that comes back later gets them back: Home Assistant restores a removed
    entity, with its entity ID and settings, when its unique ID returns.

    A group entity's unique ID is "<serial>_<group id>_<key>", such as "12345678_group2_mode".
    """
    registry = er.async_get(hass)
    prefix = f"{coordinator.info.serial_number}_"
    existing = {group.value for group in coordinator.data.groups}  # the mapping's keys: the groups that exist
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if not entity.unique_id.startswith(prefix):
            continue
        group = entity.unique_id.removeprefix(prefix).split("_", 1)[0]
        if group in _GROUP_IDS and group not in existing:
            registry.async_remove(entity.entity_id)


async def _async_info(client: AsyncSmartRelay | AsyncHANblue) -> Any:
    """What the device says about itself: a RelayInfo or a HANblueInfo."""
    try:
        info: RelayInfo | HANblueInfo = await client.info()
    except AuthenticationError as exc:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="passcode_refused", translation_placeholders={"error": str(exc)}
        ) from exc
    except IonLanError as exc:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="cannot_read", translation_placeholders={"error": str(exc)}
        ) from exc
    return info


async def async_unload_entry(hass: HomeAssistant, entry: IonConfigEntry) -> bool:
    """Unload a config entry, and close its connection."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    if unloaded:
        data = entry.runtime_data
        if data.events is not None:
            # Home Assistant cancels the task too, but only after this; stop it before the client closes.
            data.events.cancel()
            await asyncio.wait([data.events])
        await data.client.aclose()
    return unloaded

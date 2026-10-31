"""The iON integration: the iON Smart Relay and the HANblue meter reader, on the local network."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, ConfigEntryNotReady
from ion_lan import AsyncHANblue, AsyncSmartRelay, AuthenticationError, IonLanError, TLSError

from .client import async_create_client
from .const import CONF_DEVICE_TYPE, DEVICE_RELAY, DOMAIN
from .coordinator import RelayCoordinator

RELAY_PLATFORMS = [Platform.BINARY_SENSOR, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]
HANBLUE_PLATFORMS: list[Platform] = []


@dataclass
class IonData:
    """What a config entry holds while it is loaded."""

    client: AsyncSmartRelay | AsyncHANblue
    coordinator: RelayCoordinator | None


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
        coordinator = None
        if isinstance(client, AsyncSmartRelay):
            try:
                info = await client.info()
            except AuthenticationError as exc:
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="passcode_refused",
                    translation_placeholders={"error": str(exc)},
                ) from exc
            except IonLanError as exc:
                raise ConfigEntryNotReady(
                    translation_domain=DOMAIN, translation_key="cannot_read",
                    translation_placeholders={"error": str(exc)},
                ) from exc
            coordinator = RelayCoordinator(hass, entry, client, info)
            await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await client.aclose()
        raise
    entry.runtime_data = IonData(client=client, coordinator=coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IonConfigEntry) -> bool:
    """Unload a config entry, and close its connection."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    if unloaded:
        await entry.runtime_data.client.aclose()
    return unloaded

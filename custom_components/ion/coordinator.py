"""Reading the devices on a schedule."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from ion_lan import AsyncSmartRelay, AuthenticationError, IonLanError, RelayInfo, RelayReading

from .const import DOMAIN, RELAY_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class RelayCoordinator(DataUpdateCoordinator[RelayReading]):
    """Reads an iON Smart Relay every few seconds."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, relay: AsyncSmartRelay, info: RelayInfo) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {info.serial_number}",
            update_interval=RELAY_SCAN_INTERVAL,
        )
        self.relay = relay
        self.info = info

    async def _async_update_data(self) -> RelayReading:
        try:
            return await self.relay.read()
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="passcode_refused",
                translation_placeholders={"error": str(exc)},
            ) from exc
        except IonLanError as exc:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_read", translation_placeholders={"error": str(exc)}
            ) from exc

"""Reading the devices on a schedule, and following the relay's events."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.signal_type import SignalType
from ion_lan import (
    AsyncHANblue,
    AsyncSmartRelay,
    AuthenticationError,
    DeviceEvent,
    EventCursor,
    HANblueInfo,
    IonLanError,
    MeterReading,
    NoDataError,
    PowerQualityEvent,
    RelayInfo,
    RelayReading,
    RelayVariant,
)

from .const import DOMAIN, EVENTS_INTERVAL, EVENTS_RETRY, HANBLUE_SCAN_INTERVAL, RELAY_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


def power_quality_signal(entry_id: str, channel: int) -> SignalType[PowerQualityEvent]:
    """What the voltage events of one channel are sent as, to that channel's event entity."""
    return SignalType(f"{DOMAIN}_{entry_id}_power_quality_{channel}")


def device_event_signal(entry_id: str) -> SignalType[DeviceEvent]:
    """What power-ups and clock changes are sent as, to the relay's device-event entity."""
    return SignalType(f"{DOMAIN}_{entry_id}_device_event")


async def async_follow_events(hass: HomeAssistant, entry_id: str, relay: AsyncSmartRelay) -> None:
    """Send the relay's events to its event entities, from now until the task is cancelled.

    The package retries when the relay can't be reached or is busy. After any other error, wait
    and carry on from the last event delivered, so none is lost. Relay changes aren't sent: the
    switches show them.
    """
    cursor: EventCursor | None = None
    while True:
        try:
            async for event in relay.events(cursor, interval=EVENTS_INTERVAL):
                cursor = event.cursor
                if isinstance(event, PowerQualityEvent):
                    async_dispatcher_send(hass, power_quality_signal(entry_id, event.channel), event)
                elif isinstance(event, DeviceEvent):
                    async_dispatcher_send(hass, device_event_signal(entry_id), event)
        except IonLanError as exc:
            _LOGGER.warning(
                "Stopped following the events of %s, trying again in %g seconds: %s", relay.host, EVENTS_RETRY, exc
            )
        await asyncio.sleep(EVENTS_RETRY)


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

    @property
    def three_phase(self) -> bool:
        """A three-phase relay switches its channels together, and its channel 4 is the neutral."""
        return self.info.variant is RelayVariant.THREE_PHASE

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


class HANblueCoordinator(DataUpdateCoordinator[MeterReading]):
    """Reads the meter reading a HANblue last took. The HANblue reads the meter every 10 seconds or more."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, hanblue: AsyncHANblue, info: HANblueInfo) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {info.device_id}", update_interval=HANBLUE_SCAN_INTERVAL
        )
        self.hanblue = hanblue
        self.info = info

    async def _async_update_data(self) -> MeterReading:
        try:
            return await self.hanblue.read()
        except NoDataError as exc:
            # Just after it starts, or while it can't talk to the meter. At setup, this means "not ready yet".
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="no_meter_reading") from exc
        except IonLanError as exc:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_read", translation_placeholders={"error": str(exc)}
            ) from exc

"""Reading the devices on a schedule, and following the relay's events."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.signal_type import SignalType
from ion_lan import (
    AsyncHANblue,
    AsyncSmartRelay,
    AuthenticationError,
    Channel,
    DeviceEvent,
    DeviceNotReadyError,
    EventCursor,
    Group,
    HANblueInfo,
    IonLanError,
    MeterReading,
    NoDataError,
    PowerQualityEvent,
    RelayInfo,
    RelayReading,
)

from .const import DOMAIN, EVENTS_INTERVAL, EVENTS_RETRY, HANBLUE_SCAN_INTERVAL, RELAY_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

# The relay's groups and the channels in each, by id and in id order, such as
# (("group1", ("channel1", "channel2", "channel3")), ("group2", ("channel4",))).
type GroupLayout = tuple[tuple[Group, tuple[Channel, ...]], ...]


def power_quality_signal(entry_id: str, channel: Channel | str) -> SignalType[PowerQualityEvent]:
    """What the voltage events of one channel, such as "channel2", are sent as, to that channel's
    event entity. A channel number raises ChannelError: channels are named, not numbered."""
    return SignalType(f"{DOMAIN}_{entry_id}_power_quality_{Channel(channel).value}")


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


def group_layout(reading: RelayReading) -> GroupLayout:
    """The relay's groups in a reading, and the channels in each."""
    return tuple((group.group, group.channels) for group in reading.groups.values())


def describe_layout(layout: GroupLayout) -> str:
    """ "group1 (channel1, channel2, channel3); group2 (channel4)", as the ion-lan command line prints them """
    return "; ".join(
        f"{group} ({', '.join(str(channel) for channel in channels)})" for group, channels in layout
    ) or "no groups"


class RelayCoordinator(DataUpdateCoordinator[RelayReading]):
    """Reads an iON Circuits relay every few seconds.

    The relay switches its channels in groups, which an installer can change at any time. The
    entities are made for the groups of the first reading; when a later reading has other groups,
    or the same groups with other channels, the coordinator reloads the config entry, so that the
    entities match them again.
    """

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, relay: AsyncSmartRelay, info: RelayInfo) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {info.serial_number}",
            update_interval=RELAY_SCAN_INTERVAL,
        )
        self.relay = relay
        self.info = info
        # The groups the entities are made for: those of the first reading.
        self.layout: GroupLayout | None = None
        self._reloading = False

    async def _async_update_data(self) -> RelayReading:
        try:
            reading = await self.relay.read()
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="passcode_refused",
                translation_placeholders={"error": str(exc)},
            ) from exc
        except DeviceNotReadyError as exc:
            # Just after it powers up, until it has read its relays.
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="relay_starting") from exc
        except IonLanError as exc:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_read", translation_placeholders={"error": str(exc)}
            ) from exc
        self._check_groups(reading)
        return reading

    @callback
    def async_set_updated_data(self, data: RelayReading) -> None:
        """Take a reading that a command returned."""
        self._check_groups(data)
        super().async_set_updated_data(data)

    @callback
    def _check_groups(self, reading: RelayReading) -> None:
        layout = group_layout(reading)
        if self.layout is None:
            self.layout = layout
        elif layout != self.layout and not self._reloading:
            # An installer regrouped the channels. Until the reload, the entities of a group that is
            # gone show as unavailable, and the others keep working.
            _LOGGER.info(
                "The relay groups of %s changed, so its entities are made again. Now %s; before, %s",
                self.config_entry.title, describe_layout(layout), describe_layout(self.layout),
            )
            self._reloading = True
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)


class HANblueCoordinator(DataUpdateCoordinator[MeterReading]):
    """Reads the meter reading a HANblue® last took. The HANblue® reads the meter every 10 seconds or more."""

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

"""Switches: the relay of each channel, or the whole three-phase relay."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import CommandTimeoutError, IonLanError, TimetableModeError

from . import IonConfigEntry
from .const import COMMAND_TIMEOUT, DOMAIN
from .coordinator import RelayCoordinator
from .entity import RelayEntity

# The relay object sends one command at a time and queues the rest, so Home Assistant needn't.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a switch per channel, or one for a three-phase relay."""
    coordinator = entry.runtime_data.coordinator
    if not isinstance(coordinator, RelayCoordinator):
        return
    if coordinator.three_phase:
        async_add_entities([RelaySwitch(coordinator, None)])
    else:
        async_add_entities([RelaySwitch(coordinator, channel) for channel in (1, 2, 3, 4)])


class RelaySwitch(RelayEntity, SwitchEntity):
    """Closes or opens a channel's relay; on a three-phase relay (channel None), all of them."""

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator: RelayCoordinator, channel: int | None) -> None:
        super().__init__(coordinator, "relay" if channel is None else f"{channel}_relay")
        self._channel = channel
        if channel is None:
            self._attr_name = None  # the relay's main entity: it takes the device's name
        else:
            self._attr_translation_key = "channel_relay"
            self._attr_translation_placeholders = {"channel": str(channel)}

    @property
    def is_on(self) -> bool:
        channels = self.coordinator.data.channels
        if self._channel is not None:
            return channels[self._channel - 1].relay_on
        # A three-phase relay switches its channels together. Should they ever disagree, show it on:
        # power still flows somewhere.
        return any(channel.relay_on for channel in channels)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_switch(False)

    async def _async_switch(self, on: bool) -> None:
        relay = self.coordinator.relay
        channels = () if self._channel is None else (self._channel,)
        try:
            if on:
                reading = await relay.turn_on(*channels, timeout=COMMAND_TIMEOUT)
            else:
                reading = await relay.turn_off(*channels, timeout=COMMAND_TIMEOUT)
        except TimetableModeError as exc:
            if self._channel is None:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="timetable_mode") from exc
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="timetable_mode_channel",
                translation_placeholders={"channel": str(self._channel)},
            ) from exc
        except CommandTimeoutError as exc:
            await self.coordinator.async_request_refresh()
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_timeout",
                translation_placeholders={"seconds": f"{COMMAND_TIMEOUT:g}"},
            ) from exc
        except IonLanError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed",
                translation_placeholders={"error": str(exc)},
            ) from exc
        # The first reading that shows the change: every entity of the relay gets it.
        self.coordinator.async_set_updated_data(reading)

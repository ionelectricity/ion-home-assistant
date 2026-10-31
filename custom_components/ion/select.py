"""Selects: whether a channel follows its timetable or switch commands."""

from __future__ import annotations

from dataclasses import replace

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import IonLanError, RelayMode

from . import IonConfigEntry
from .const import DOMAIN
from .coordinator import RelayCoordinator
from .entity import RelayEntity

# The relay object sends one command at a time and queues the rest, so Home Assistant needn't.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a mode select per channel, or one for a three-phase relay."""
    coordinator = entry.runtime_data.coordinator
    if not isinstance(coordinator, RelayCoordinator):
        return
    if coordinator.three_phase:
        async_add_entities([ModeSelect(coordinator, None)])
    else:
        async_add_entities([ModeSelect(coordinator, channel) for channel in (1, 2, 3, 4)])


class ModeSelect(RelayEntity, SelectEntity):
    """Manual (the channel takes switch commands) or timetable (it follows its timetable and ignores them).

    Channel None: the whole three-phase relay.
    """

    _attr_options = [RelayMode.MANUAL.value, RelayMode.TIMETABLE.value]

    def __init__(self, coordinator: RelayCoordinator, channel: int | None) -> None:
        super().__init__(coordinator, "mode" if channel is None else f"{channel}_mode")
        self._channel = channel
        if channel is None:
            self._attr_translation_key = "mode"
        else:
            self._attr_translation_key = "channel_mode"
            self._attr_translation_placeholders = {"channel": str(channel)}

    def _numbers(self) -> set[int]:
        if self._channel is None:
            return {channel.channel for channel in self.coordinator.data.channels}
        return {self._channel}

    @property
    def current_option(self) -> str | None:
        modes = {c.mode for c in self.coordinator.data.channels if c.channel in self._numbers()}
        if len(modes) != 1:
            return None  # a three-phase relay whose channels disagree
        mode = modes.pop()
        return mode.value if mode is not None else None  # None: firmware that doesn't report the mode

    async def async_select_option(self, option: str) -> None:
        mode = RelayMode(option)
        channels = () if self._channel is None else (self._channel,)
        try:
            await self.coordinator.relay.set_mode(mode, *channels)
        except IonLanError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed",
                translation_placeholders={"error": str(exc)},
            ) from exc
        # The relay confirmed the mode in its answer. Its readings show it within 3 seconds; until
        # then, show the mode it took rather than the one it had.
        reading = self.coordinator.data
        numbers = self._numbers()
        channels_now = tuple(replace(c, mode=mode) if c.channel in numbers else c for c in reading.channels)
        self.coordinator.async_set_updated_data(replace(reading, channels=channels_now))

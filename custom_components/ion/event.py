"""Event entities: each channel's voltage events, and the relay's power-ups and clock changes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.signal_type import SignalType
from ion_lan import DeviceEvent, DeviceEventKind, PowerQualityEvent, PowerQualityKind

from . import IonConfigEntry
from .coordinator import RelayCoordinator, device_event_signal, power_quality_signal
from .entity import RelayEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add an event entity per channel for its voltage events, and one for the relay's own events."""
    coordinator = entry.runtime_data.coordinator
    if not isinstance(coordinator, RelayCoordinator):
        return
    async_add_entities(
        [
            *(VoltageEvents(coordinator, power_quality_signal(entry.entry_id, ch), ch) for ch in (1, 2, 3, 4)),
            DeviceEvents(coordinator, device_event_signal(entry.entry_id)),
        ]
    )


def _iso(time: datetime | None) -> str | None:
    return time.isoformat() if time is not None else None


class _RelayEvents(RelayEntity, EventEntity):
    """Fires when the events task sends an event on the entity's signal."""

    def __init__(self, coordinator: RelayCoordinator, key: str, signal: SignalType[Any]) -> None:
        super().__init__(coordinator, key)
        self._signal = signal

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, self._signal, self._async_handle))

    @callback
    def _async_handle(self, event: Any) -> None:
        raise NotImplementedError


class VoltageEvents(_RelayEvents):
    """A channel's voltage events: interruptions, dips, swells and rapid voltage changes (IEC 61000-4-30).

    Attributes: start (when the event began), duration in seconds, voltage in V (the residual voltage
    of a dip or an interruption, the peak of a swell, the largest change of a rapid voltage change),
    and steady_state_change in V (between the steady voltages before and after).
    """

    _attr_event_types = [kind.value for kind in PowerQualityKind]

    def __init__(self, coordinator: RelayCoordinator, signal: SignalType[PowerQualityEvent], channel: int) -> None:
        super().__init__(coordinator, f"{channel}_voltage_events", signal)
        if not self.three_phase:
            self._attr_translation_key = "channel_voltage_events"
            self._attr_translation_placeholders = {"channel": str(channel)}
        elif channel == 4:  # a three-phase relay's channel 4 is the neutral
            self._attr_translation_key = "neutral_voltage_events"
        else:
            self._attr_translation_key = "phase_voltage_events"
            self._attr_translation_placeholders = {"phase": f"L{channel}"}

    @callback
    def _async_handle(self, event: PowerQualityEvent) -> None:
        self._trigger_event(
            event.kind.value,
            {
                "start": _iso(event.start),
                "duration": event.duration,
                "voltage": event.voltage,
                "steady_state_change": event.steady_state_change,
            },
        )
        self.async_write_ha_state()


class DeviceEvents(_RelayEvents):
    """The relay's power-ups and clock changes. Attributes: time (when the relay logged the event, by
    its own clock), and clock_before and clock_after when the relay logged them."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_event_types = [kind.value for kind in DeviceEventKind]
    _attr_translation_key = "device_events"

    def __init__(self, coordinator: RelayCoordinator, signal: SignalType[DeviceEvent]) -> None:
        super().__init__(coordinator, "device_events", signal)

    @callback
    def _async_handle(self, event: DeviceEvent) -> None:
        attributes = {"time": _iso(event.time)}
        if event.clock_before is not None:
            attributes["clock_before"] = _iso(event.clock_before)
        if event.clock_after is not None:
            attributes["clock_after"] = _iso(event.clock_after)
        self._trigger_event(event.kind.value, attributes)
        self.async_write_ha_state()

"""Sensors: the relay's measurements, per channel and in total."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import ChannelReading, RelayReading, RelayVariant

from . import IonConfigEntry
from .coordinator import RelayCoordinator
from .entity import RelayEntity

# The entities read the coordinator's data, so they never ask the device themselves.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ChannelSensorDescription(SensorEntityDescription):
    """A measurement of one channel."""

    value: Callable[[ChannelReading], float]


@dataclass(frozen=True, kw_only=True)
class RelaySensorDescription(SensorEntityDescription):
    """A measurement of the whole relay."""

    value: Callable[[RelayReading], float | None]
    three_phase_only: bool = False


_ENERGY = {
    "device_class": SensorDeviceClass.ENERGY,
    "native_unit_of_measurement": UnitOfEnergy.WATT_HOUR,
    "suggested_unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
    "suggested_display_precision": 2,
    "state_class": SensorStateClass.TOTAL_INCREASING,
}
_POWER = {
    "device_class": SensorDeviceClass.POWER,
    "native_unit_of_measurement": UnitOfPower.WATT,
    "suggested_display_precision": 0,
    "state_class": SensorStateClass.MEASUREMENT,
}
_VOLTAGE = {
    "device_class": SensorDeviceClass.VOLTAGE,
    "native_unit_of_measurement": UnitOfElectricPotential.VOLT,
    "suggested_display_precision": 1,
    "state_class": SensorStateClass.MEASUREMENT,
}
_CURRENT = {
    "device_class": SensorDeviceClass.CURRENT,
    "native_unit_of_measurement": UnitOfElectricCurrent.AMPERE,
    "suggested_display_precision": 2,
    "state_class": SensorStateClass.MEASUREMENT,
}
_THD = {
    "native_unit_of_measurement": PERCENTAGE,
    "suggested_display_precision": 1,
    "state_class": SensorStateClass.MEASUREMENT,
    "entity_registry_enabled_default": False,
}

CHANNEL_SENSORS: tuple[ChannelSensorDescription, ...] = (
    ChannelSensorDescription(key="voltage", value=lambda c: c.voltage, **_VOLTAGE),
    ChannelSensorDescription(key="current", value=lambda c: c.current, **_CURRENT),
    ChannelSensorDescription(key="active_power", value=lambda c: c.active_power, **_POWER),
    ChannelSensorDescription(
        key="apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda c: c.apparent_power,
    ),
    ChannelSensorDescription(
        key="power_factor",
        device_class=SensorDeviceClass.POWER_FACTOR,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda c: c.power_factor,
    ),
    ChannelSensorDescription(key="energy_imported", value=lambda c: c.energy_imported, **_ENERGY),
    ChannelSensorDescription(key="energy_exported", value=lambda c: c.energy_exported, **_ENERGY),
    ChannelSensorDescription(key="voltage_thd", value=lambda c: c.voltage_thd * 100, **_THD),
    ChannelSensorDescription(key="current_thd", value=lambda c: c.current_thd * 100, **_THD),
)

RELAY_SENSORS: tuple[RelaySensorDescription, ...] = (
    RelaySensorDescription(key="total_active_power", translation_key="total_active_power",
                           value=lambda r: r.active_power, **_POWER),
    RelaySensorDescription(key="total_energy_imported", translation_key="total_energy_imported",
                           value=lambda r: r.energy_imported, **_ENERGY),
    RelaySensorDescription(key="total_energy_exported", translation_key="total_energy_exported",
                           value=lambda r: r.energy_exported, **_ENERGY),
    RelaySensorDescription(
        key="frequency",
        translation_key="frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.channels[0].frequency,
    ),
    # On a three-phase relay, channel 4 is the neutral.
    RelaySensorDescription(key="neutral_current", translation_key="neutral_current", three_phase_only=True,
                           value=lambda r: r.neutral_current, **_CURRENT),
    RelaySensorDescription(key="neutral_voltage", translation_key="neutral_voltage", three_phase_only=True,
                           value=lambda r: r.channels[3].voltage, **_VOLTAGE),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the relay's sensors."""
    coordinator = entry.runtime_data.coordinator
    if not isinstance(coordinator, RelayCoordinator):
        return
    three_phase = coordinator.info.variant is RelayVariant.THREE_PHASE
    channels = (1, 2, 3) if three_phase else (1, 2, 3, 4)
    entities: list[SensorEntity] = [
        ChannelSensor(coordinator, description, channel) for channel in channels for description in CHANNEL_SENSORS
    ]
    entities += [
        RelaySensor(coordinator, description)
        for description in RELAY_SENSORS
        if three_phase or not description.three_phase_only
    ]
    async_add_entities(entities)


class ChannelSensor(RelayEntity, SensorEntity):
    """A measurement of one channel: on a three-phase relay, of one phase."""

    entity_description: ChannelSensorDescription

    def __init__(self, coordinator: RelayCoordinator, description: ChannelSensorDescription, channel: int) -> None:
        super().__init__(coordinator, f"{channel}_{description.key}")
        self.entity_description = description
        self._index = channel - 1
        if self.three_phase:
            self._attr_translation_key = f"phase_{description.key}"
            self._attr_translation_placeholders = {"phase": f"L{channel}"}
        else:
            self._attr_translation_key = f"channel_{description.key}"
            self._attr_translation_placeholders = {"channel": str(channel)}

    @property
    def native_value(self) -> float:
        return self.entity_description.value(self.coordinator.data.channels[self._index])


class RelaySensor(RelayEntity, SensorEntity):
    """A measurement of the whole relay."""

    entity_description: RelaySensorDescription

    def __init__(self, coordinator: RelayCoordinator, description: RelaySensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value(self.coordinator.data)

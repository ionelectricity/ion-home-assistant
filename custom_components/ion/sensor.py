"""Sensors: the relay's measurements, per channel and in total, the mode of each relay group, and the
meter's measurements, through a HANblue®."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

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
    UnitOfReactiveEnergy,
    UnitOfReactivePower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import (
    Channel,
    ChannelReading,
    MeterReading,
    PhaseReading,
    RelayGroup,
    RelayMode,
    RelayReading,
    TariffReading,
)

from . import IonConfigEntry
from .coordinator import HANblueCoordinator, RelayCoordinator
from .entity import GroupEntity, HANblueEntity, RelayEntity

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
        # The relay measures the frequency on each channel, all on the same supply: show channel1's.
        value=lambda r: r.channels[Channel.CHANNEL1].frequency,
    ),
)

# The modes a relay reports for a group. UNKNOWN, a mode the package doesn't know, shows as the
# sensor's unknown state.
REPORTED_MODES = [mode.value for mode in RelayMode if mode is not RelayMode.UNKNOWN]


@dataclass(frozen=True, kw_only=True)
class MeterSensorDescription(SensorEntityDescription):
    """A value of the meter as a whole."""

    value: Callable[[MeterReading], float | int | None]


@dataclass(frozen=True, kw_only=True)
class PhaseSensorDescription(SensorEntityDescription):
    """A value of one of the meter's phases."""

    value: Callable[[PhaseReading], float | None]


@dataclass(frozen=True, kw_only=True)
class TariffSensorDescription(SensorEntityDescription):
    """An energy counter of one of the meter's tariffs."""

    value: Callable[[TariffReading], float | None]


_REACTIVE_ENERGY = {
    "device_class": SensorDeviceClass.REACTIVE_ENERGY,
    "native_unit_of_measurement": UnitOfReactiveEnergy.VOLT_AMPERE_REACTIVE_HOUR,
    "suggested_unit_of_measurement": UnitOfReactiveEnergy.KILO_VOLT_AMPERE_REACTIVE_HOUR,
    "suggested_display_precision": 2,
    "state_class": SensorStateClass.TOTAL_INCREASING,
}

METER_SENSORS: tuple[MeterSensorDescription, ...] = (
    MeterSensorDescription(key="active_power", translation_key="power", value=lambda r: r.active_power, **_POWER),
    MeterSensorDescription(
        key="reactive_power",
        translation_key="reactive_power",
        device_class=SensorDeviceClass.REACTIVE_POWER,
        native_unit_of_measurement=UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.reactive_power,
    ),
    MeterSensorDescription(
        key="apparent_power",
        translation_key="apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.apparent_power,
    ),
    MeterSensorDescription(key="current", translation_key="current", value=lambda r: r.current, **_CURRENT),
    MeterSensorDescription(
        key="power_factor",
        translation_key="power_factor",
        device_class=SensorDeviceClass.POWER_FACTOR,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.power_factor,
    ),
    MeterSensorDescription(
        key="frequency",
        translation_key="frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.frequency,
    ),
    MeterSensorDescription(key="neutral_current", translation_key="neutral_current",
                           value=lambda r: r.neutral_current, **_CURRENT),
    MeterSensorDescription(key="energy_imported", translation_key="energy_imported",
                           value=lambda r: r.energy_imported, **_ENERGY),
    MeterSensorDescription(key="energy_exported", translation_key="energy_exported",
                           value=lambda r: r.energy_exported, **_ENERGY),
    MeterSensorDescription(key="reactive_energy_imported", translation_key="reactive_energy_imported",
                           value=lambda r: r.reactive_energy_imported, **_REACTIVE_ENERGY),
    MeterSensorDescription(key="reactive_energy_exported", translation_key="reactive_energy_exported",
                           value=lambda r: r.reactive_energy_exported, **_REACTIVE_ENERGY),
    # A number with no unit: Home Assistant shows its history as a timeline of tariffs.
    MeterSensorDescription(key="active_tariff", translation_key="active_tariff", value=lambda r: r.active_tariff),
)

PHASE_SENSORS: tuple[PhaseSensorDescription, ...] = (
    PhaseSensorDescription(key="voltage", value=lambda p: p.voltage, **_VOLTAGE),
    PhaseSensorDescription(key="current", value=lambda p: p.current, **_CURRENT),
    PhaseSensorDescription(key="active_power", value=lambda p: p.active_power, **_POWER),
    PhaseSensorDescription(
        key="power_factor",
        device_class=SensorDeviceClass.POWER_FACTOR,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda p: p.power_factor,
    ),
)

TARIFF_SENSORS: tuple[TariffSensorDescription, ...] = (
    TariffSensorDescription(key="energy_imported", value=lambda t: t.energy_imported, **_ENERGY),
    TariffSensorDescription(key="energy_exported", value=lambda t: t.energy_exported, **_ENERGY),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of the relay or the HANblue®."""
    coordinator = entry.runtime_data.coordinator
    if isinstance(coordinator, HANblueCoordinator):
        async_add_entities(_hanblue_sensors(coordinator))
        return
    reading = coordinator.data
    entities: list[SensorEntity] = [
        ChannelSensor(coordinator, description, channel.channel)
        for channel in reading.channels.values()
        for description in CHANNEL_SENSORS
    ]
    entities += [RelaySensor(coordinator, description) for description in RELAY_SENSORS]
    entities += [GroupModeSensor(coordinator, group) for group in reading.groups.values()]
    async_add_entities(entities)


class ChannelSensor(RelayEntity, SensorEntity):
    """A measurement of one channel, named by its id: "channel1 voltage", with the unique ID
    "<serial>_channel1_voltage"."""

    entity_description: ChannelSensorDescription

    def __init__(self, coordinator: RelayCoordinator, description: ChannelSensorDescription, channel: Channel) -> None:
        super().__init__(coordinator, f"{channel.value}_{description.key}")
        self.entity_description = description
        self._channel = channel
        self._attr_translation_key = f"channel_{description.key}"
        self._attr_translation_placeholders = {"channel": channel.value}

    @property
    def native_value(self) -> float:
        return self.entity_description.value(self.coordinator.data.channels[self._channel])


class RelaySensor(RelayEntity, SensorEntity):
    """A measurement of the whole relay."""

    entity_description: RelaySensorDescription

    def __init__(self, coordinator: RelayCoordinator, description: RelaySensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value(self.coordinator.data)


class GroupModeSensor(GroupEntity, SensorEntity):
    """The mode the relay reports for a group, which says what drives it.

    Attributes: cause, why demand management acted or which protection tripped, as the relay names
    it ("demandcontrol", "overvoltage"); pending_mode, the mode a change is on its way to.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = REPORTED_MODES
    _attr_translation_key = "group_reported_mode"

    def __init__(self, coordinator: RelayCoordinator, group: RelayGroup) -> None:
        super().__init__(coordinator, group, "reported_mode")

    @property
    def native_value(self) -> str | None:
        group = self.relay_group
        if group is None or group.mode is RelayMode.UNKNOWN:
            return None
        return group.mode.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        group = self.relay_group
        if group is None:
            return {"cause": None, "pending_mode": None}
        pending = group.mode_pending.value if group.mode_pending is not None else None
        return {"cause": group.mode_cause, "pending_mode": pending}


def _hanblue_sensors(coordinator: HANblueCoordinator) -> list[SensorEntity]:
    """A sensor for each value the meter reports, as its first reading shows them. Meters differ:
    single-phase or three-phase, with or without frequency or neutral current."""
    reading = coordinator.data
    entities: list[SensorEntity] = [
        MeterSensor(coordinator, description) for description in METER_SENSORS if description.value(reading) is not None
    ]
    for phase in reading.phases:
        entities += [
            PhaseSensor(coordinator, description, phase.phase)
            for description in PHASE_SENSORS
            if description.value(phase) is not None
        ]
    for tariff in reading.tariffs:
        # Meters keep six tariff registers, and the ones the contract doesn't use read zero: start those disabled.
        used = bool(tariff.energy_imported or tariff.energy_exported)
        entities += [
            TariffSensor(coordinator, description, tariff.tariff, used)
            for description in TARIFF_SENSORS
            if description.value(tariff) is not None
        ]
    return entities


class MeterSensor(HANblueEntity, SensorEntity):
    """A value of the meter as a whole."""

    entity_description: MeterSensorDescription

    def __init__(self, coordinator: HANblueCoordinator, description: MeterSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | int | None:
        return self.entity_description.value(self.coordinator.data)


class PhaseSensor(HANblueEntity, SensorEntity):
    """A value of one of the meter's phases, L1 to L3."""

    entity_description: PhaseSensorDescription

    def __init__(self, coordinator: HANblueCoordinator, description: PhaseSensorDescription, phase: int) -> None:
        super().__init__(coordinator, f"l{phase}_{description.key}")
        self.entity_description = description
        self._phase = phase
        self._attr_translation_key = f"phase_{description.key}"
        self._attr_translation_placeholders = {"phase": f"L{phase}"}

    @property
    def native_value(self) -> float | None:
        found = next((p for p in self.coordinator.data.phases if p.phase == self._phase), None)
        return self.entity_description.value(found) if found is not None else None


class TariffSensor(HANblueEntity, SensorEntity):
    """An energy counter of one of the meter's tariffs (rates), numbered from 1."""

    entity_description: TariffSensorDescription

    def __init__(
        self, coordinator: HANblueCoordinator, description: TariffSensorDescription, tariff: int, enabled: bool
    ) -> None:
        super().__init__(coordinator, f"tariff_{tariff}_{description.key}")
        self.entity_description = description
        self._tariff = tariff
        self._attr_translation_key = f"tariff_{description.key}"
        self._attr_translation_placeholders = {"tariff": str(tariff)}
        self._attr_entity_registry_enabled_default = enabled

    @property
    def native_value(self) -> float | None:
        found = next((t for t in self.coordinator.data.tariffs if t.tariff == self._tariff), None)
        return self.entity_description.value(found) if found is not None else None

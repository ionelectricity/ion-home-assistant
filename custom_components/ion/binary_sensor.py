"""Binary sensors: whether the relay's measurements are stale, and whether the meter lets power through."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import IonConfigEntry
from .coordinator import HANblueCoordinator, RelayCoordinator
from .entity import HANblueEntity, RelayEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the relay's or the HANblue's binary sensors."""
    coordinator = entry.runtime_data.coordinator
    if isinstance(coordinator, RelayCoordinator):
        async_add_entities([StaleMeasurements(coordinator)])
    elif isinstance(coordinator, HANblueCoordinator) and coordinator.data.supply_on is not None:
        async_add_entities([MeterSupply(coordinator)])


class StaleMeasurements(RelayEntity, BinarySensorEntity):
    """On when the relay's measurements are more than 30 seconds old, which points to a fault inside it."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "stale"

    def __init__(self, coordinator: RelayCoordinator) -> None:
        super().__init__(coordinator, "stale")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.stale


class MeterSupply(HANblueEntity, BinarySensorEntity):
    """On while the meter's own breaker lets power through to the installation."""

    _attr_device_class = BinarySensorDeviceClass.POWER
    _attr_translation_key = "supply"

    def __init__(self, coordinator: HANblueCoordinator) -> None:
        super().__init__(coordinator, "supply")

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.supply_on

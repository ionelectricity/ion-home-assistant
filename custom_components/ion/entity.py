"""The base of the iON entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from ion_lan import RelayVariant

from .const import DOMAIN, MANUFACTURER
from .coordinator import HANblueCoordinator, RelayCoordinator

_MODELS = {
    RelayVariant.FOUR_SINGLE_PHASE: "Four single-phase channels",
    RelayVariant.THREE_PHASE: "Three-phase",
}


class RelayEntity(CoordinatorEntity[RelayCoordinator]):
    """An entity of an iON Smart Relay, on the relay's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RelayCoordinator, key: str) -> None:
        super().__init__(coordinator)
        info = coordinator.info
        self._attr_unique_id = f"{info.serial_number}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.serial_number)},
            manufacturer=MANUFACTURER,
            model="iON Smart Relay",
            model_id=_MODELS.get(info.variant, str(info.variant)),
            name=f"iON Smart Relay {info.serial_number}",
            serial_number=info.serial_number,
            sw_version=info.firmware_version,
            configuration_url=coordinator.relay.url if "://" in coordinator.relay.url else None,
        )

    @property
    def three_phase(self) -> bool:
        return self.coordinator.three_phase


class HANblueEntity(CoordinatorEntity[HANblueCoordinator]):
    """An entity of a HANblue, on the HANblue's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: HANblueCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device_id = coordinator.info.device_id
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer=MANUFACTURER,
            model="HANblue",
            name=f"HANblue {device_id}",
            configuration_url=coordinator.hanblue.url if "://" in coordinator.hanblue.url else None,
        )

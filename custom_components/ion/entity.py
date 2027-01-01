"""The base of the iON entities."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from ion_lan import CommandTimeoutError, Group, GroupError, IonLanError, RelayGroup, RelayModeError, RelayReading

from . import const
from .const import DOMAIN, MANUFACTURER
from .coordinator import HANblueCoordinator, RelayCoordinator


class RelayEntity(CoordinatorEntity[RelayCoordinator]):
    """An entity of an iON Circuits relay (the iON 4-Circuit Smart Relay), on the relay's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RelayCoordinator, key: str) -> None:
        super().__init__(coordinator)
        info = coordinator.info
        self._attr_unique_id = f"{info.serial_number}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.serial_number)},
            manufacturer=MANUFACTURER,
            model="iON 4-Circuit Smart Relay",
            name=f"iON Circuits {info.serial_number}",
            serial_number=info.serial_number,
            sw_version=info.firmware_version or None,
            configuration_url=coordinator.relay.url if "://" in coordinator.relay.url else None,
        )


class GroupEntity(RelayEntity):
    """An entity of one relay group: channels whose relays switch together, with one mode.

    It is made for the group as the relay had it at setup. When an installer regroups the channels,
    the coordinator reloads the config entry; until then, the entity of a group that is gone shows
    as unavailable. The group is named by its id, such as "group1", in the unique ID
    ("<serial>_group1_<key>"), the name and the messages.
    """

    def __init__(self, coordinator: RelayCoordinator, group: RelayGroup, key: str) -> None:
        super().__init__(coordinator, f"{group.group.value}_{key}")
        self.group_id: Group = group.group
        self._attr_translation_placeholders = {"group": group.group.value}

    @property
    def relay_group(self) -> RelayGroup | None:
        """The group in the latest reading, or None when it is gone."""
        return self.coordinator.data.groups.get(self.group_id)

    @property
    def available(self) -> bool:
        return super().available and self.relay_group is not None

    async def _async_command(
        self,
        command: Callable[[float], Awaitable[RelayReading]],
        refused: Callable[[RelayModeError], Awaitable[HomeAssistantError]],
        timeout_key: str,
    ) -> None:
        """Send a command for the group, and give every entity of the relay the reading it returns.

        `command` gets the seconds the relay may take. `refused` turns the package's RelayModeError
        (and RelayLockedError) into the error to show.
        """
        group = {"group": self.group_id.value}
        timeout = const.COMMAND_TIMEOUT
        try:
            reading = await command(timeout)
        except RelayModeError as exc:
            raise await refused(exc) from exc
        except GroupError as exc:
            # Gone since the last reading: this reading notices it, and reloads the entities.
            await self.coordinator.async_refresh()
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="group_gone", translation_placeholders=group
            ) from exc
        except CommandTimeoutError as exc:
            await self.coordinator.async_refresh()  # so that the entities show what the relay did
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=timeout_key,
                translation_placeholders={**group, "seconds": f"{timeout:g}"},
            ) from exc
        except IonLanError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed",
                translation_placeholders={"error": str(exc)},
            ) from exc
        self.coordinator.async_set_updated_data(reading)


class HANblueEntity(CoordinatorEntity[HANblueCoordinator]):
    """An entity of a HANblue® meter reader, on its device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: HANblueCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device_id = coordinator.info.device_id
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer=MANUFACTURER,
            model="HANblue®",
            # Without the ®, which would put "_r_" in every entity ID: Home Assistant makes them from
            # this name, and slugify() writes ® as "(r)". So they stay sensor.hanblue_<device ID>_...
            name=f"HANblue {device_id}",
            configuration_url=coordinator.hanblue.url if "://" in coordinator.hanblue.url else None,
        )

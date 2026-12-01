"""Switches: the relays of each relay group, which switch together."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import RelayGroup, RelayLockedError, RelayModeError

from . import IonConfigEntry
from .const import DOMAIN
from .coordinator import RelayCoordinator
from .entity import GroupEntity

# The relay object sends one command at a time and queues the rest, so Home Assistant needn't.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a switch per relay group."""
    coordinator = entry.runtime_data.coordinator
    if isinstance(coordinator, RelayCoordinator):
        async_add_entities(GroupSwitch(coordinator, group) for group in coordinator.data.groups)


class GroupSwitch(GroupEntity, SwitchEntity):
    """Closes or opens the relays of a group's channels, together.

    The relay takes switch commands for a group only in manual override (and during a schedule
    override), so the switch refuses them in the other modes, as the package does, before anything
    is sent. Named after the group and its channels: "Group 1: channels 1, 2, 3".
    """

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator: RelayCoordinator, group: RelayGroup) -> None:
        super().__init__(coordinator, group, "relay")
        self._attr_translation_key = "group_relay" if len(group.channels) > 1 else "group_relay_one_channel"
        self._attr_translation_placeholders = {
            "group": str(group.group),
            "channels": ", ".join(str(channel) for channel in group.channels),
        }

    @property
    def suggested_object_id(self) -> str:
        """An entity ID without the channels, such as switch.ion_smart_relay_12345678_group_1: the
        channels change when an installer regroups them, and the entity ID stays."""
        return f"Group {self.group_number}"

    @property
    def is_on(self) -> bool | None:
        group = self.relay_group
        return group.on if group is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        group = self.relay_group
        return {"channels": list(group.channels) if group is not None else []}

    async def async_turn_on(self, **kwargs: Any) -> None:
        relay, group = self.coordinator.relay, self.group_number
        await self._async_command(lambda timeout: relay.turn_on(group, timeout=timeout), self._refused,
                                  "command_timeout")

    async def async_turn_off(self, **kwargs: Any) -> None:
        relay, group = self.coordinator.relay, self.group_number
        await self._async_command(lambda timeout: relay.turn_off(group, timeout=timeout), self._refused,
                                  "command_timeout")

    async def _refused(self, exc: RelayModeError) -> HomeAssistantError:
        """The package sent nothing: the group is locked, or its mode doesn't take switch commands."""
        # Read the relay again, so that the entities show what the package saw.
        await self.coordinator.async_refresh()
        group = self.relay_group
        if isinstance(exc, RelayLockedError):
            key = "group_locked"
        elif group is not None and group.mode_pending is not None:
            key = "group_mode_changing"
        else:
            key = "group_not_manual"
        return ServiceValidationError(
            translation_domain=DOMAIN, translation_key=key, translation_placeholders={"group": str(self.group_number)}
        )

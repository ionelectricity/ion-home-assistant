"""Buttons: release a locked relay group."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import IonLanError, RelayGroup, RelayMode, RelayModeError

from . import IonConfigEntry
from .const import DOMAIN
from .coordinator import RelayCoordinator
from .entity import GroupEntity

# The relay object sends one command at a time and queues the rest, so Home Assistant needn't.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a release button per relay group."""
    coordinator = entry.runtime_data.coordinator
    if isinstance(coordinator, RelayCoordinator):
        async_add_entities(ReleaseButton(coordinator, group) for group in coordinator.data.groups.values())


class ReleaseButton(GroupEntity, ButtonEntity):
    """Releases a locked group: one whose protection tripped (fault), or that someone switched by
    hand on the panel (local control). The group goes to manual override, with its relays as they
    are. A group that isn't locked is left as it is."""

    _attr_translation_key = "group_release"

    def __init__(self, coordinator: RelayCoordinator, group: RelayGroup) -> None:
        super().__init__(coordinator, group, "release")

    async def async_press(self) -> None:
        relay, group_id = self.coordinator.relay, self.group_id
        placeholders = {"group": group_id.value}
        # Ask the relay rather than trust the last reading: releasing a group that someone else
        # released meanwhile would change its mode.
        try:
            groups = await relay.read_groups()
        except IonLanError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed",
                translation_placeholders={"error": str(exc)},
            ) from exc
        group = groups.get(group_id)  # by id; None for a group that is gone
        if group is not None and not group.locked:
            await self.coordinator.async_request_refresh()
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="group_not_locked", translation_placeholders=placeholders
            )
        # A group that is gone raises GroupError here, which _async_command reports.
        await self._async_command(
            lambda timeout: relay.set_mode(RelayMode.MANUAL_OVERRIDE, group_id, timeout=timeout), self._refused,
            "mode_timeout",
        )

    async def _refused(self, exc: RelayModeError) -> HomeAssistantError:
        # The relay refused the release, for example while another mode change is under way.
        await self.coordinator.async_request_refresh()
        return HomeAssistantError(
            translation_domain=DOMAIN, translation_key="mode_refused",
            translation_placeholders={"group": self.group_id.value, "error": str(exc)},
        )

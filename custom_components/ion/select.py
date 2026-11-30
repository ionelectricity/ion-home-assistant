"""Selects: what drives each relay group, its schedule, switch commands or demand management."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from ion_lan import RelayGroup, RelayLockedError, RelayMode, RelayModeError

from . import IonConfigEntry
from .const import DOMAIN
from .coordinator import RelayCoordinator
from .entity import GroupEntity

# The relay object sends one command at a time and queues the rest, so Home Assistant needn't.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a mode select per relay group."""
    coordinator = entry.runtime_data.coordinator
    if isinstance(coordinator, RelayCoordinator):
        async_add_entities(GroupModeSelect(coordinator, group) for group in coordinator.data.groups)


def chosen_mode(group: RelayGroup) -> RelayMode | None:
    """The mode a group was given, as far as the relay's report shows it: the mode a change is on
    its way to, else the reported mode. A schedule override is a switch command on top of the
    schedule, until the schedule's next event, so it shows as the schedule. None for a mode that
    can't be chosen: the relay's internal timetable, a lock, or a mode the package doesn't know."""
    mode = group.mode_pending if group.mode_pending is not None else group.mode
    if mode is RelayMode.SCHEDULE_OVERRIDE:
        mode = RelayMode.SCHEDULE
    return mode if mode in RelayMode.COMMANDABLE else None


class GroupModeSelect(GroupEntity, SelectEntity):
    """The group's mode: its schedule, manual override (switch commands) or demand management.

    Manual override also releases a locked group, and is the only mode a locked group takes. The
    relay needs 3 seconds between a mode change and a switch command; the package waits for them.
    """

    _attr_options = [mode.value for mode in RelayMode.COMMANDABLE]
    _attr_translation_key = "group_mode"

    def __init__(self, coordinator: RelayCoordinator, group: RelayGroup) -> None:
        super().__init__(coordinator, group, "mode")

    @property
    def current_option(self) -> str | None:
        group = self.relay_group
        mode = chosen_mode(group) if group is not None else None
        return mode.value if mode is not None else None

    async def async_select_option(self, option: str) -> None:
        relay, group, mode = self.coordinator.relay, self.group_number, RelayMode(option)
        await self._async_command(lambda timeout: relay.set_mode(mode, group, timeout=timeout), self._refused,
                                  "mode_timeout")

    async def _refused(self, exc: RelayModeError) -> HomeAssistantError:
        placeholders = {"group": str(self.group_number)}
        if isinstance(exc, RelayLockedError):  # nothing was sent
            return ServiceValidationError(
                translation_domain=DOMAIN, translation_key="group_locked_mode", translation_placeholders=placeholders
            )
        # The relay refused the change, for example while another one is under way.
        await self.coordinator.async_request_refresh()
        return HomeAssistantError(
            translation_domain=DOMAIN, translation_key="mode_refused",
            translation_placeholders={**placeholders, "error": str(exc)},
        )

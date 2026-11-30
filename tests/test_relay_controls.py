"""The switches, mode selects and release buttons of the relay groups, against the simulated relays."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .conftest import Simulator, relay_entry, set_up, translated
from .test_relay_sensors import entity_id

PATCH_RELAYS = "/api/relays"
PATCH_MODES = "/api/relays/modes"


async def call(hass: HomeAssistant, service: str, entity: str, **data: Any) -> None:
    domain = entity.split(".")[0]
    await hass.services.async_call(domain, service, {ATTR_ENTITY_ID: entity, **data}, blocking=True)


def key_of(error: pytest.ExceptionInfo[HomeAssistantError]) -> str:
    """The translation key of an error, once its message is checked."""
    translated(error.value)
    return str(error.value.translation_key)


def group_entities(hass: HomeAssistant, group: int) -> tuple[str, str, str, str, str]:
    """The switch, mode select, reported mode, locked sensor and release button of a group."""
    return (
        entity_id(hass, "switch", f"SIM00001_group_{group}_relay"),
        entity_id(hass, "select", f"SIM00001_group_{group}_mode"),
        entity_id(hass, "sensor", f"SIM00001_group_{group}_reported_mode"),
        entity_id(hass, "binary_sensor", f"SIM00001_group_{group}_locked"),
        entity_id(hass, "button", f"SIM00001_group_{group}_release"),
    )


async def test_switch_a_group(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    switch, mode, reported, _, _ = group_entities(hass, 3)
    assert switch == "switch.ion_smart_relay_sim00001_group_3"
    assert hass.states.get(switch).attributes["friendly_name"] == "iON Smart Relay SIM00001 Group 3: channel 3"
    assert hass.states.get(switch).attributes["channels"] == [3]
    assert hass.states.get(switch).state == STATE_OFF
    assert mode == "select.ion_smart_relay_sim00001_group_3_mode"
    assert hass.states.get(mode).attributes["friendly_name"] == "iON Smart Relay SIM00001 Group 3 mode"
    assert hass.states.get(mode).attributes["options"] == ["schedule", "manual_override", "managed"]
    assert hass.states.get(mode).state == "schedule"

    # On its schedule, the group would ignore the command: refused before anything is sent.
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_on", switch)
    assert key_of(refused) == "group_not_manual"
    assert refused.value.translation_placeholders == {"group": "3"}
    assert "Set Group 3 mode to Manual override first" in str(refused.value)
    assert await hass.async_add_executor_job(relay.commands, PATCH_RELAYS) == []

    await call(hass, "select_option", mode, option="manual_override")
    assert hass.states.get(mode).state == "manual_override"  # at once, from the reading the command returned
    assert hass.states.get(reported).state == "manual_override"
    await call(hass, "turn_on", switch)  # waits the 3 s the relay needs after a mode change
    assert hass.states.get(switch).state == STATE_ON
    state = await hass.async_add_executor_job(relay.state)
    assert state["modes"]["group_3"] == "manual_override" and state["on"] == [True, True, True, False]

    await call(hass, "turn_off", switch)
    assert hass.states.get(switch).state == STATE_OFF
    assert (await hass.async_add_executor_job(relay.state))["on"] == [True, True, False, False]

    await call(hass, "select_option", mode, option="schedule")
    assert hass.states.get(mode).state == "schedule"
    assert (await hass.async_add_executor_job(relay.state))["modes"]["group_3"] == "schedule"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_group_of_three_channels(hass: HomeAssistant, grouped_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(grouped_relay.port))
    switches = [s for s in hass.states.async_all("switch")]
    assert sorted(s.entity_id for s in switches) == [
        "switch.ion_smart_relay_sim00001_group_1", "switch.ion_smart_relay_sim00001_group_2",
    ]
    switch, mode, _, _, _ = group_entities(hass, 1)
    assert hass.states.get(switch).attributes["friendly_name"] == "iON Smart Relay SIM00001 Group 1: channels 1, 2, 3"
    assert hass.states.get(switch).attributes["channels"] == [1, 2, 3]
    assert hass.states.get(switch).state == STATE_ON
    assert hass.states.get(entity_id(hass, "switch", "SIM00001_group_2_relay")).attributes["friendly_name"] == (
        "iON Smart Relay SIM00001 Group 2: channel 4"
    )

    await call(hass, "select_option", mode, option="manual_override")
    await call(hass, "turn_off", switch)
    assert hass.states.get(switch).state == STATE_OFF
    assert (await hass.async_add_executor_job(grouped_relay.state))["on"] == [False, False, False, False]
    commands = await hass.async_add_executor_job(grouped_relay.commands, PATCH_RELAYS)
    assert [c["body"] for c in commands] == [{"desired": {"group_1": False}}]  # one command for the group
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_demand_management(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    switch, mode, reported, _, _ = group_entities(hass, 1)
    await call(hass, "select_option", mode, option="managed")
    assert hass.states.get(mode).state == "managed"
    assert hass.states.get(reported).state == "managed"
    assert (await hass.async_add_executor_job(relay.state))["modes"]["group_1"] == "managed"

    # Demand management acts: the mode stays, with its cause.
    await hass.async_add_executor_job(relay.control, {"chip_mode": {"1": "managed_energycredit"}})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(mode).state == "managed"
    assert hass.states.get(reported).attributes["cause"] == "energycredit"
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_off", switch)
    assert key_of(refused) == "group_not_manual"

    await call(hass, "select_option", mode, option="schedule")
    assert hass.states.get(reported).state == "schedule"
    assert hass.states.get(reported).attributes["cause"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_schedule_override(hass: HomeAssistant, relay_with_overrides: Simulator) -> None:
    # Firmware built with schedule overrides takes a switch command for a group on its schedule. The
    # package can't tell how the firmware was built, so only another app can start an override here.
    entry = await set_up(hass, relay_entry(relay_with_overrides.port))
    switch, mode, reported, _, _ = group_entities(hass, 1)
    another_app = relay_with_overrides.send_as_another_app
    assert await hass.async_add_executor_job(another_app, "PATCH", PATCH_RELAYS, {"desired": {"group_1": False}}) == 202
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(reported).state == "schedule_override"
    assert hass.states.get(mode).state == "schedule"  # an override on top of the schedule, until its next event

    # During the override, the group takes switch commands.
    await call(hass, "turn_on", switch)
    assert hass.states.get(switch).state == STATE_ON
    # Choosing the schedule again ends the override.
    await call(hass, "select_option", mode, option="schedule")
    assert hass.states.get(reported).state == "schedule"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_release_a_locked_group(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    switch, mode, reported, locked, release = group_entities(hass, 2)
    assert release == "button.ion_smart_relay_sim00001_release_group_2"
    assert hass.states.get(release).attributes["friendly_name"] == "iON Smart Relay SIM00001 Release group 2"

    # A group that isn't locked has nothing to release: nothing is sent.
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "press", release)
    assert key_of(refused) == "group_not_locked"
    assert await hass.async_add_executor_job(relay.commands, PATCH_MODES) == []

    await hass.async_add_executor_job(relay.control, {"fault": {"2": "maxcurrent"}})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(locked).state == STATE_ON
    assert hass.states.get(mode).state == STATE_UNKNOWN  # a lock isn't a mode to choose
    assert (hass.states.get(reported).state, hass.states.get(reported).attributes["cause"]) == ("fault", "maxcurrent")

    # A locked group takes no switch command, and no mode but manual override.
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_on", switch)
    assert key_of(refused) == "group_locked"
    assert refused.value.translation_placeholders == {"group": "2"}
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "select_option", mode, option="schedule")
    assert key_of(refused) == "group_locked_mode"
    assert await hass.async_add_executor_job(relay.commands, PATCH_MODES) == []

    await call(hass, "press", release)
    assert hass.states.get(locked).state == STATE_OFF
    assert hass.states.get(reported).state == "manual_override"
    assert hass.states.get(mode).state == "manual_override"
    assert hass.states.get(switch).state == STATE_OFF  # the release leaves the relays as they are
    commands = await hass.async_add_executor_job(relay.commands, PATCH_MODES)
    assert [c["body"] for c in commands] == [{"group_2": "manual_override"}]
    await call(hass, "turn_on", switch)
    assert hass.states.get(switch).state == STATE_ON

    # Local control: someone switched group 1 by hand on the panel. Manual override in the select
    # doesn't release it, so that an automation that puts every group in manual override can't
    # clear a lock by the way: only the button does.
    switch, mode, _, locked, release = group_entities(hass, 1)
    await hass.async_add_executor_job(relay.control, {"local_control": {"1": False}})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(locked).state == STATE_ON
    assert hass.states.get(switch).state == STATE_OFF
    sent = len(await hass.async_add_executor_job(relay.commands, PATCH_MODES))
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "select_option", mode, option="manual_override")
    assert key_of(refused) == "group_locked_mode"
    assert len(await hass.async_add_executor_job(relay.commands, PATCH_MODES)) == sent  # nothing sent
    assert hass.states.get(locked).state == STATE_ON
    await call(hass, "press", release)
    assert hass.states.get(locked).state == STATE_OFF
    assert hass.states.get(mode).state == "manual_override"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_relay_that_doesnt_switch(
    hass: HomeAssistant, relay: Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.ion.const.COMMAND_TIMEOUT", 1.5)
    entry = await set_up(hass, relay_entry(relay.port))
    switch, mode, reported, _, _ = group_entities(hass, 1)
    await call(hass, "select_option", mode, option="manual_override")
    # The measuring chip ignores every command for group 1, and the relay gives up on a mode change
    # only after 30 s.
    await hass.async_add_executor_job(relay.control, {"stuck": [1], "transition_timeout": 30})
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "turn_off", switch)
    assert key_of(failed) == "command_timeout"
    assert failed.value.translation_placeholders == {"group": "1", "seconds": "1.5"}
    assert hass.states.get(switch).state == STATE_ON

    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "select_option", mode, option="managed")
    assert key_of(failed) == "mode_timeout"
    # The change is still under way: the select shows where it goes, the sensor what the relay reports.
    assert hass.states.get(mode).state == "managed"
    assert hass.states.get(reported).state == "manual_override"
    assert hass.states.get(reported).attributes["pending_mode"] == "managed"
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_on", switch)
    assert key_of(refused) == "group_mode_changing"
    # The relay refuses another mode change while one is under way.
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "select_option", mode, option="schedule")
    assert key_of(failed) == "mode_refused"
    assert str(failed.value).startswith("Group 1 keeps its mode. The relay refused the mode schedule for group 1")
    assert "pending transition" in failed.value.translation_placeholders["error"]

    relay.stop()
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "select_option", entity_id(hass, "select", "SIM00001_group_2_mode"), option="managed")
    assert key_of(failed) == "command_failed"
    assert await hass.config_entries.async_unload(entry.entry_id)

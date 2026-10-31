"""The relay's switches and mode selects, against the simulated relays."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .conftest import Simulator, relay_entry, set_up
from .test_relay_sensors import entity_id

MANUAL, TIMETABLE = 1, 0  # the simulator's mode numbers


async def call(hass: HomeAssistant, service: str, entity: str, **data: Any) -> None:
    domain = entity.split(".")[0]
    await hass.services.async_call(domain, service, {ATTR_ENTITY_ID: entity, **data}, blocking=True)


async def test_switch_a_channel(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    switch = entity_id(hass, "switch", "SIM00001_3_relay")
    mode = entity_id(hass, "select", "SIM00001_3_mode")
    assert hass.states.get(switch).attributes["friendly_name"] == "iON Smart Relay SIM00001 Channel 3"
    assert hass.states.get(switch).state == STATE_OFF
    assert hass.states.get(mode).attributes["friendly_name"] == "iON Smart Relay SIM00001 Channel 3 mode"
    assert hass.states.get(mode).attributes["options"] == ["manual", "timetable"]
    assert hass.states.get(mode).state == "timetable"

    # On its timetable, the channel would ignore the command: refused before anything is sent.
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_on", switch)
    assert refused.value.translation_key == "timetable_mode_channel"
    assert refused.value.translation_placeholders == {"channel": "3"}

    await call(hass, "select_option", mode, option="manual")
    assert hass.states.get(mode).state == "manual"  # at once, before the next reading
    await call(hass, "turn_on", switch)
    assert hass.states.get(switch).state == STATE_ON
    state = await hass.async_add_executor_job(relay.state)
    assert state["modes"][2] == MANUAL and state["on"] == [True, True, True, False]

    await call(hass, "turn_off", switch)
    assert hass.states.get(switch).state == STATE_OFF
    assert (await hass.async_add_executor_job(relay.state))["on"] == [True, True, False, False]

    await call(hass, "select_option", mode, option="timetable")
    assert hass.states.get(mode).state == "timetable"
    assert (await hass.async_add_executor_job(relay.state))["modes"] == [TIMETABLE] * 4
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_three_phase_relay_switches_as_one(hass: HomeAssistant, three_phase_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(three_phase_relay.port))
    registry = er.async_get(hass)
    switches = [e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "switch"]
    selects = [e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "select"]
    assert [e.unique_id for e in switches] == ["SIM00001_relay"]
    assert [e.unique_id for e in selects] == ["SIM00001_mode"]
    switch, mode = switches[0].entity_id, selects[0].entity_id
    assert hass.states.get(switch).attributes["friendly_name"] == "iON Smart Relay SIM00001"
    assert hass.states.get(switch).state == STATE_ON
    assert hass.states.get(mode).attributes["friendly_name"] == "iON Smart Relay SIM00001 Mode"

    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "turn_off", switch)
    assert refused.value.translation_key == "timetable_mode"

    await call(hass, "select_option", mode, option="manual")
    await call(hass, "turn_off", switch)
    assert hass.states.get(switch).state == STATE_OFF
    state = await hass.async_add_executor_job(three_phase_relay.state)
    assert state["modes"] == [MANUAL] * 4 and state["on"] == [False] * 4
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_relay_that_doesnt_switch(
    hass: HomeAssistant, relay: Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.ion.switch.COMMAND_TIMEOUT", 1.5)
    entry = await set_up(hass, relay_entry(relay.port))
    switch = entity_id(hass, "switch", "SIM00001_1_relay")
    await call(hass, "select_option", entity_id(hass, "select", "SIM00001_1_mode"), option="manual")
    await hass.async_add_executor_job(relay.control, {"lock": [1]})  # as if its protection held it
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "turn_off", switch)
    assert failed.value.translation_key == "command_timeout"
    assert failed.value.translation_placeholders == {"seconds": "1.5"}
    assert hass.states.get(switch).state == STATE_ON

    relay.stop()
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "select_option", entity_id(hass, "select", "SIM00001_2_mode"), option="manual")
    assert failed.value.translation_key == "command_failed"
    assert await hass.config_entries.async_unload(entry.entry_id)

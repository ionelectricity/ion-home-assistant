"""The relay's sensors and binary sensors, against the simulated relays."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ion.const import CONF_PASSCODE, DOMAIN

from .conftest import Simulator, relay_entry, set_up
from .test_config_flow import closed_port


def entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found, f"no {platform} with the unique ID {unique_id}"
    return found


def value(hass: HomeAssistant, unique_id: str) -> float:
    state = hass.states.get(entity_id(hass, "sensor", unique_id))
    assert state is not None
    return float(state.state)


async def test_a_relay(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    assert entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    sensors = [e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "sensor"]
    # Nine per channel, the totals and the frequency, and a reported mode per group (one per channel here).
    assert len(sensors) == 4 * 9 + 4 + 4
    assert not [e for e in sensors if "neutral" in e.unique_id or "phase" in e.unique_id]

    voltage = entity_id(hass, "sensor", "SIM00001_channel1_voltage")
    assert voltage == "sensor.ion_circuits_sim00001_channel1_voltage"
    assert hass.states.get(voltage).attributes["friendly_name"] == "iON Circuits SIM00001 channel1 voltage"
    assert hass.states.get(voltage).attributes["unit_of_measurement"] == "V"
    assert 220 < float(hass.states.get(voltage).state) < 240
    assert value(hass, "SIM00001_channel2_active_power") < 0  # the simulated inverter exports
    assert value(hass, "SIM00001_channel3_current") == 0  # channel3's relay is off
    channels = ("channel1", "channel2", "channel3", "channel4")
    powers = [value(hass, f"SIM00001_{channel}_active_power") for channel in channels]
    assert abs(value(hass, "SIM00001_total_active_power") - sum(powers)) < 1
    assert 49 < value(hass, "SIM00001_frequency") < 51

    energy = hass.states.get(entity_id(hass, "sensor", "SIM00001_channel1_energy_imported"))
    assert energy.attributes["unit_of_measurement"] == "kWh"  # the package gives Wh
    assert energy.attributes["state_class"] == "total_increasing"
    assert 100 < float(energy.state) < 200

    # Apparent power and harmonic distortion start disabled.
    for key in ("apparent_power", "voltage_thd", "current_thd"):
        disabled = registry.async_get(entity_id(hass, "sensor", f"SIM00001_channel1_{key}")).disabled_by
        assert disabled is er.RegistryEntryDisabler.INTEGRATION

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "SIM00001"), entry.entry_id)
    assert (device.manufacturer, device.model, device.model_id) == ("Semitrónica", "iON 4-Circuit Smart Relay", None)
    assert device.name == "iON Circuits SIM00001"
    assert (device.serial_number, device.sw_version) == ("SIM00001", "2.3.0")
    assert device.configuration_url == f"http://127.0.0.1:{relay.port}"

    assert hass.states.get(entity_id(hass, "binary_sensor", "SIM00001_stale")).state == STATE_OFF
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_group_modes_and_locks(hass: HomeAssistant, grouped_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(grouped_relay.port))
    mode = entity_id(hass, "sensor", "SIM00001_group1_reported_mode")
    locked = entity_id(hass, "binary_sensor", "SIM00001_group1_locked")
    assert (mode, locked) == (
        "sensor.ion_circuits_sim00001_group1_reported_mode", "binary_sensor.ion_circuits_sim00001_group1_locked"
    )
    state = hass.states.get(mode)
    assert state.attributes["friendly_name"] == "iON Circuits SIM00001 group1 reported mode"
    assert state.attributes["device_class"] == "enum"
    assert state.attributes["options"] == [
        "schedule", "manual_override", "managed", "schedule_override", "local_control", "timetable", "fault",
    ]
    assert state.state == "schedule"
    assert state.attributes["cause"] is None and state.attributes["pending_mode"] is None
    assert hass.states.get(locked).attributes["friendly_name"] == "iON Circuits SIM00001 group1 locked"
    assert hass.states.get(locked).attributes["device_class"] == "problem"
    assert hass.states.get(locked).state == STATE_OFF

    async def change(actions: dict) -> None:
        await hass.async_add_executor_job(grouped_relay.control, actions)
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    # Demand management, and why it acts.
    await change({"chip_mode": {"1": "managed_demandcontrol"}})
    assert hass.states.get(mode).state == "managed"
    assert hass.states.get(mode).attributes["cause"] == "demandcontrol"
    assert hass.states.get(locked).state == STATE_OFF

    # A protection trips: the group is locked, and its relays open.
    await change({"fault": {"1": "overvoltage"}})
    assert hass.states.get(mode).state == "fault"
    assert hass.states.get(mode).attributes["cause"] == "overvoltage"
    assert hass.states.get(locked).state == STATE_ON
    assert hass.states.get(entity_id(hass, "switch", "SIM00001_group1_relay")).state == STATE_OFF

    # Someone switches group2 by hand on the panel: locked too.
    group2 = entity_id(hass, "binary_sensor", "SIM00001_group2_locked")
    await change({"local_control": {"2": True}})
    assert hass.states.get(entity_id(hass, "sensor", "SIM00001_group2_reported_mode")).state == "local_control"
    assert hass.states.get(group2).state == STATE_ON

    # The relay's internal timetable drives group2 now: no longer locked.
    await change({"chip_mode": {"2": "timetable"}})
    assert hass.states.get(entity_id(hass, "sensor", "SIM00001_group2_reported_mode")).state == "timetable"
    assert hass.states.get(group2).state == STATE_OFF
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_stale_then_unavailable(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    coordinator = entry.runtime_data.coordinator
    await hass.async_add_executor_job(relay.control, {"data_state": "old"})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "binary_sensor", "SIM00001_stale")).state == STATE_ON

    relay.stop()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", "SIM00001_channel1_voltage")).state == STATE_UNAVAILABLE
    assert hass.states.get(entity_id(hass, "switch", "SIM00001_group1_relay")).state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_waits_for_a_relay_that_doesnt_answer(hass: HomeAssistant, socket_enabled: None) -> None:
    entry = await set_up(hass, relay_entry(closed_port()))
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_waits_for_a_relay_that_is_starting(hass: HomeAssistant, starting_relay: Simulator) -> None:
    # Until it has read its relays after powering up, the relay answers 503; the package asks
    # again a few times, then the setup is tried again later.
    entry = await set_up(hass, relay_entry(starting_relay.port))
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "starting" in str(entry.reason)

    await hass.async_add_executor_job(starting_relay.control, {"not_ready": 0})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_changed_passcode_asks_for_the_new_one(hass: HomeAssistant, relay_with_passcode: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay_with_passcode.port, **{CONF_PASSCODE: "12345678"}))
    assert entry.state is ConfigEntryState.LOADED
    await hass.async_add_executor_job(relay_with_passcode.control, {"passcode": "87654321"})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN, match_context={"source": SOURCE_REAUTH})
    assert len(flows) == 1 and flows[0]["step_id"] == "reauth_confirm"
    assert await hass.config_entries.async_unload(entry.entry_id)

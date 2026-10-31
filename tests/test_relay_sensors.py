"""The relay's sensors and binary sensor, against the simulated relays."""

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


async def test_a_four_channel_relay(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    assert entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    sensors = [e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "sensor"]
    assert len(sensors) == 4 * 9 + 4  # nine per channel, and the totals and the frequency
    assert not [e for e in sensors if "neutral" in e.unique_id]

    voltage = hass.states.get(entity_id(hass, "sensor", "SIM00001_1_voltage"))
    assert voltage.attributes["friendly_name"] == "iON Smart Relay SIM00001 Channel 1 voltage"
    assert voltage.attributes["unit_of_measurement"] == "V"
    assert 220 < float(voltage.state) < 240
    assert value(hass, "SIM00001_2_active_power") < 0  # the simulated inverter exports
    assert value(hass, "SIM00001_3_current") == 0  # channel 3's relay is off
    powers = [value(hass, f"SIM00001_{n}_active_power") for n in (1, 2, 3, 4)]
    assert abs(value(hass, "SIM00001_total_active_power") - sum(powers)) < 1
    assert 49 < value(hass, "SIM00001_frequency") < 51

    energy = hass.states.get(entity_id(hass, "sensor", "SIM00001_1_energy_imported"))
    assert energy.attributes["unit_of_measurement"] == "kWh"  # the package gives Wh
    assert energy.attributes["state_class"] == "total_increasing"
    assert 100 < float(energy.state) < 200

    # Apparent power and harmonic distortion start disabled.
    for key in ("apparent_power", "voltage_thd", "current_thd"):
        disabled = registry.async_get(entity_id(hass, "sensor", f"SIM00001_1_{key}")).disabled_by
        assert disabled is er.RegistryEntryDisabler.INTEGRATION

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "SIM00001"), entry.entry_id)
    assert (device.manufacturer, device.model) == ("Semitrónica", "iON Smart Relay")
    assert device.model_id == "Four single-phase channels"
    assert (device.serial_number, device.sw_version) == ("SIM00001", "1.4.2")
    assert device.configuration_url == f"http://127.0.0.1:{relay.port}"

    assert hass.states.get(entity_id(hass, "binary_sensor", "SIM00001_stale")).state == STATE_OFF
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_a_three_phase_relay(hass: HomeAssistant, three_phase_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(three_phase_relay.port))
    voltage = hass.states.get(entity_id(hass, "sensor", "SIM00001_1_voltage"))
    assert voltage.attributes["friendly_name"] == "iON Smart Relay SIM00001 L1 voltage"
    registry = er.async_get(hass)
    sensors = {e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "sensor"}
    assert not [u for u in sensors if u.startswith("SIM00001_4_")]  # channel 4 is the neutral
    assert 0 < value(hass, "SIM00001_neutral_current") < 2
    assert value(hass, "SIM00001_neutral_voltage") < 5
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "SIM00001"), entry.entry_id)
    assert device.model_id == "Three-phase"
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
    assert hass.states.get(entity_id(hass, "sensor", "SIM00001_1_voltage")).state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_waits_for_a_relay_that_doesnt_answer(hass: HomeAssistant, socket_enabled: None) -> None:
    entry = await set_up(hass, relay_entry(closed_port()))
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_a_changed_passcode_asks_for_the_new_one(hass: HomeAssistant, locked_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(locked_relay.port, **{CONF_PASSCODE: "12345678"}))
    assert entry.state is ConfigEntryState.LOADED
    await hass.async_add_executor_job(locked_relay.control, {"passcode": "87654321"})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN, match_context={"source": SOURCE_REAUTH})
    assert len(flows) == 1 and flows[0]["step_id"] == "reauth_confirm"
    assert await hass.config_entries.async_unload(entry.entry_id)

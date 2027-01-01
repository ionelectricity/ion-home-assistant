"""The sensors and the binary sensor of the HANblue®, against the simulated HANblue®."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ion.const import DOMAIN

from .conftest import Simulator, hanblue_entry, set_up
from .test_relay_sensors import entity_id, value

ID = "sim-hanblue-0001"


def sensor_keys(hass: HomeAssistant, entry_id: str) -> set[str]:
    """The sensors' unique IDs, without the device ID in front."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    return {e.unique_id.removeprefix(f"{ID}_") for e in entries if e.domain == "sensor"}


async def test_a_three_phase_meter(hass: HomeAssistant, hanblue: Simulator) -> None:
    entry = await set_up(hass, hanblue_entry(hanblue.port))
    assert entry.state is ConfigEntryState.LOADED

    # A sensor for each value the meter reports. The simulated one reports no frequency or neutral current.
    meter = {
        "active_power", "reactive_power", "apparent_power", "current", "power_factor", "energy_imported",
        "energy_exported", "reactive_energy_imported", "reactive_energy_exported", "active_tariff",
    }
    phases = {f"l{n}_{key}" for n in (1, 2, 3) for key in ("voltage", "current", "active_power", "power_factor")}
    tariffs = {f"tariff_{n}_{key}" for n in range(1, 7) for key in ("energy_imported", "energy_exported")}
    assert sensor_keys(hass, entry.entry_id) == meter | phases | tariffs

    # The device's name has no ®, so the entity IDs are as in version 0.2: sensor.hanblue_<device ID>_...
    assert entity_id(hass, "sensor", f"{ID}_active_power") == "sensor.hanblue_sim_hanblue_0001_power"
    assert entity_id(hass, "sensor", f"{ID}_l2_voltage") == "sensor.hanblue_sim_hanblue_0001_l2_voltage"
    assert entity_id(hass, "sensor", f"{ID}_tariff_1_energy_imported") == (
        "sensor.hanblue_sim_hanblue_0001_tariff_1_energy_imported"
    )
    power = hass.states.get(entity_id(hass, "sensor", f"{ID}_active_power"))
    assert power.attributes["friendly_name"] == f"HANblue {ID} Power"
    assert power.attributes["unit_of_measurement"] == "W"
    assert float(power.state) > 0
    assert float(power.state) == sum(value(hass, f"{ID}_l{n}_active_power") for n in (1, 2, 3))
    voltage = hass.states.get(entity_id(hass, "sensor", f"{ID}_l2_voltage"))
    assert voltage.attributes["friendly_name"] == f"HANblue {ID} L2 voltage"
    assert 225 < float(voltage.state) < 236
    power_factor = hass.states.get(entity_id(hass, "sensor", f"{ID}_l3_power_factor"))
    assert power_factor.attributes["friendly_name"] == f"HANblue {ID} L3 power factor"
    assert float(power_factor.state) == pytest.approx(0.93)

    energy = hass.states.get(entity_id(hass, "sensor", f"{ID}_energy_imported"))
    assert energy.attributes["unit_of_measurement"] == "kWh"  # the package gives Wh
    assert energy.attributes["state_class"] == "total_increasing"
    assert 4339 <= float(energy.state) < 4400
    reactive = hass.states.get(entity_id(hass, "sensor", f"{ID}_reactive_energy_imported"))
    assert reactive.attributes["unit_of_measurement"] == "kvarh"
    assert value(hass, f"{ID}_active_tariff") in (1, 2, 3)

    tariff = hass.states.get(entity_id(hass, "sensor", f"{ID}_tariff_1_energy_imported"))
    assert tariff.attributes["friendly_name"] == f"HANblue {ID} Tariff 1 energy imported"
    assert abs(float(tariff.state) - 2481) < 50
    # Tariffs 4 to 6 read zero on this meter, so their sensors start disabled.
    registry = er.async_get(hass)
    for n in (4, 5, 6):
        disabled = registry.async_get(entity_id(hass, "sensor", f"{ID}_tariff_{n}_energy_imported")).disabled_by
        assert disabled is er.RegistryEntryDisabler.INTEGRATION
    assert registry.async_get(entity_id(hass, "sensor", f"{ID}_tariff_3_energy_imported")).disabled_by is None

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, ID), entry.entry_id)
    assert (device.manufacturer, device.model, device.name) == ("Semitrónica", "HANblue®", f"HANblue {ID}")
    assert device.configuration_url == f"http://127.0.0.1:{hanblue.port}"

    supply = entity_id(hass, "binary_sensor", f"{ID}_supply")
    assert hass.states.get(supply).state == STATE_ON
    assert hass.states.get(supply).attributes["device_class"] == "power"
    await hass.async_add_executor_job(hanblue.control, {"supply_on": False})  # the meter's breaker opens
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(supply).state == STATE_OFF
    assert value(hass, f"{ID}_active_power") == 0
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_single_phase_meter(hass: HomeAssistant, single_phase_hanblue: Simulator) -> None:
    entry = await set_up(hass, hanblue_entry(single_phase_hanblue.port))
    phase_keys = {key for key in sensor_keys(hass, entry.entry_id) if key.startswith("l")}
    assert phase_keys == {"l1_voltage", "l1_current", "l1_active_power", "l1_power_factor"}
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_no_meter_reading_yet(hass: HomeAssistant, hanblue: Simulator) -> None:
    # Just after it starts, a HANblue® has no reading: setup waits and tries again.
    await hass.async_add_executor_job(hanblue.control, {"snapshot": {}})
    entry = await set_up(hass, hanblue_entry(hanblue.port))
    assert entry.state is ConfigEntryState.SETUP_RETRY

    await hass.async_add_executor_job(hanblue.control, {"snapshot": None})  # it has read the meter
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    hanblue.stop()
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", f"{ID}_active_power")).state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(entry.entry_id)

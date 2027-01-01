"""An upgrade in place from version 0.2, which numbered channels and groups. Version 0.2 had no
users, so nothing is migrated: this checks what the README's "Upgrading from 0.2" says happens."""

from __future__ import annotations

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ion.const import DOMAIN

from .conftest import Simulator, relay_entry
from .test_relay_sensors import entity_id

# Some entities of the relay SIM00001 as version 0.2 registered them: (platform, unique ID): entity ID.
VERSION_0_2 = {
    ("sensor", "SIM00001_1_voltage"): "sensor.ion_smart_relay_sim00001_channel_1_voltage",
    ("switch", "SIM00001_group_1_relay"): "switch.ion_smart_relay_sim00001_group_1",
    ("switch", "SIM00001_group_3_relay"): "switch.ion_smart_relay_sim00001_group_3",
    ("sensor", "SIM00001_total_active_power"): "sensor.ion_smart_relay_sim00001_total_power",
}


async def test_an_upgrade_in_place(hass: HomeAssistant, relay: Simulator) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="SIM00001", title="iON Smart Relay SIM00001", data=dict(relay_entry(relay.port).data)
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "SIM00001")}, manufacturer="Semitrónica",
        model="iON Smart Relay", name="iON Smart Relay SIM00001",
    )
    registry = er.async_get(hass)
    for (platform, unique_id), old in VERSION_0_2.items():
        registry.async_get_or_create(
            platform, DOMAIN, unique_id, config_entry=entry, device_id=device.id,
            suggested_object_id=old.split(".", 1)[1], has_entity_name=True,
        )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # The device takes its new name and model; the entry keeps its title.
    device = dr.async_get(hass).async_get(device.id)
    assert (device.name, device.model) == ("iON Circuits SIM00001", "iON 4-Circuit Smart Relay")
    assert entry.title == "iON Smart Relay SIM00001"

    # An entity of the relay as a whole kept its unique ID, so it keeps its entity ID too.
    assert entity_id(hass, "sensor", "SIM00001_total_active_power") == "sensor.ion_smart_relay_sim00001_total_power"
    assert hass.states.get("sensor.ion_smart_relay_sim00001_total_power").state != STATE_UNAVAILABLE

    # The channel and group entities are new ones, and the 0.2 ones stay, no longer provided.
    assert entity_id(hass, "sensor", "SIM00001_channel1_voltage") == "sensor.ion_circuits_sim00001_channel1_voltage"
    assert entity_id(hass, "switch", "SIM00001_group1_relay") == "switch.ion_circuits_sim00001_group1"
    for (platform, unique_id), old in VERSION_0_2.items():
        if unique_id != "SIM00001_total_active_power":
            assert registry.async_get_entity_id(platform, DOMAIN, unique_id) == old
            assert hass.states.get(old) is None  # no entity provides it

    # A regroup removes the entities of the groups that are gone, and leaves the 0.2 ones alone:
    # their unique IDs don't start with a group id.
    await hass.async_add_executor_job(relay.control, {"groups": [1, 1, 1, 2]})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("switch", DOMAIN, "SIM00001_group3_relay") is None
    assert registry.async_get_entity_id("switch", DOMAIN, "SIM00001_group_3_relay") == VERSION_0_2[
        ("switch", "SIM00001_group_3_relay")
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)

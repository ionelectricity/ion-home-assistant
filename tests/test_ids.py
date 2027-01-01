"""Channels and relay groups by id, never by number, in everything a user of the relay reads or
writes (ion-lan#7): unique IDs, entity IDs, names and attributes. The messages are in
test_relay_controls.py and test_relay_groups.py."""

from __future__ import annotations

import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import Simulator, relay_entry, set_up

# How version 0.2 numbered them: "Group 1: channels 1, 2, 3", group_1, "Channel 1", SIM00001_1_voltage.
NUMBERED = re.compile(r"(?i)\b(channels?|groups?)[ _:]+\d|_\d_")

# The channel sensors: their key, and their entity ID and name after the channel's id.
CHANNEL_SENSORS = {
    "voltage": ("voltage", "voltage"),
    "current": ("current", "current"),
    "active_power": ("power", "power"),
    "apparent_power": ("apparent_power", "apparent power"),
    "power_factor": ("power_factor", "power factor"),
    "energy_imported": ("energy_imported", "energy imported"),
    "energy_exported": ("energy_exported", "energy exported"),
    "voltage_thd": ("voltage_thd", "voltage THD"),
    "current_thd": ("current_thd", "current THD"),
}


def expected(groups: dict[str, str]) -> dict[str, tuple[str, str]]:
    """unique ID: (entity ID, name without the device's) of every entity of the relay SIM00001, whose
    groups are `groups`, such as {"group1": "channel1, channel2, channel3", "group2": "channel4"}."""
    device = "ion_circuits_sim00001"
    entities: dict[str, tuple[str, str]] = {}
    for channel in ("channel1", "channel2", "channel3", "channel4"):
        for key, (object_id, name) in CHANNEL_SENSORS.items():
            entities[f"SIM00001_{channel}_{key}"] = (f"sensor.{device}_{channel}_{object_id}", f"{channel} {name}")
        entities[f"SIM00001_{channel}_voltage_events"] = (
            f"event.{device}_{channel}_voltage_events", f"{channel} voltage events"
        )
    for group, channels in groups.items():
        entities |= {
            f"SIM00001_{group}_relay": (f"switch.{device}_{group}", f"{group} ({channels})"),
            f"SIM00001_{group}_mode": (f"select.{device}_{group}_mode", f"{group} mode"),
            f"SIM00001_{group}_reported_mode": (f"sensor.{device}_{group}_reported_mode", f"{group} reported mode"),
            f"SIM00001_{group}_locked": (f"binary_sensor.{device}_{group}_locked", f"{group} locked"),
            f"SIM00001_{group}_release": (f"button.{device}_release_{group}", f"Release {group}"),
        }
    entities |= {
        "SIM00001_total_active_power": (f"sensor.{device}_total_power", "Total power"),
        "SIM00001_total_energy_imported": (f"sensor.{device}_total_energy_imported", "Total energy imported"),
        "SIM00001_total_energy_exported": (f"sensor.{device}_total_energy_exported", "Total energy exported"),
        "SIM00001_frequency": (f"sensor.{device}_frequency", "Frequency"),
        "SIM00001_stale": (f"binary_sensor.{device}_stale_measurements", "Stale measurements"),
        "SIM00001_device_events": (f"event.{device}_device_events", "Device events"),
    }
    return entities


async def test_every_entity_of_a_relay(hass: HomeAssistant, grouped_relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(grouped_relay.port))
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    found = {entity.unique_id: (entity.entity_id, entity.original_name) for entity in entities}
    assert found == expected({"group1": "channel1, channel2, channel3", "group2": "channel4"})

    for entity in entities:
        state = hass.states.get(entity.entity_id)
        if state is None:  # disabled at first
            continue
        assert state.attributes["friendly_name"] == f"iON Circuits SIM00001 {entity.original_name}"
        for name, attribute in state.attributes.items():
            assert not NUMBERED.search(f"{name} {attribute}"), f"{entity.entity_id}: {name} {attribute}"
    switches = {group: hass.states.get(f"switch.ion_circuits_sim00001_{group}") for group in ("group1", "group2")}
    assert {group: state.attributes["channels"] for group, state in switches.items()} == {
        "group1": ["channel1", "channel2", "channel3"], "group2": ["channel4"],
    }
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_relay_as_it_leaves_the_factory(hass: HomeAssistant, relay: Simulator) -> None:
    # Each channel is a group of its own: group1 holds channel1, and so on.
    entry = await set_up(hass, relay_entry(relay.port))
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    found = {entity.unique_id: (entity.entity_id, entity.original_name) for entity in entities}
    assert found == expected({"group1": "channel1", "group2": "channel2", "group3": "channel3", "group4": "channel4"})
    assert await hass.config_entries.async_unload(entry.entry_id)

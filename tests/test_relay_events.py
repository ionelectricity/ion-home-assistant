"""The relay's event entities, and the task that follows its events, against the simulated relays."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from ion_lan import Channel, ChannelError, PowerQualityEvent

from custom_components.ion.client import async_create_client
from custom_components.ion.const import CONF_PASSCODE
from custom_components.ion.coordinator import async_follow_events, power_quality_signal

from .conftest import Simulator, relay_entry, set_up
from .test_relay_sensors import entity_id


@pytest.fixture(autouse=True)
def check_events_often(monkeypatch: pytest.MonkeyPatch) -> None:
    """The package's shortest interval, 3 s, instead of 5 s."""
    monkeypatch.setattr("custom_components.ion.coordinator.EVENTS_INTERVAL", 3.0)


async def wait_for(condition: Callable[[], bool], timeout: float = 15) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.1)


async def first_check() -> None:
    """Give the events task time for its first check: it takes the events from then on."""
    await asyncio.sleep(1)


async def test_voltage_and_device_events(
    hass: HomeAssistant, relay: Simulator, caplog: pytest.LogCaptureFixture
) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    voltage = entity_id(hass, "event", "SIM00001_channel2_voltage_events")
    assert voltage == "event.ion_circuits_sim00001_channel2_voltage_events"
    device = entity_id(hass, "event", "SIM00001_device_events")
    state = hass.states.get(voltage)
    assert state.state == STATE_UNKNOWN
    assert state.attributes["friendly_name"] == "iON Circuits SIM00001 channel2 voltage events"
    assert state.attributes["event_types"] == ["interruption", "dip", "swell", "rapid_voltage_change", "other"]

    await first_check()
    # A dip on channel2. The simulator's test interface numbers the channels from 1 (and the relay's
    # own log counts them from 0); ion-lan gives the integration the id.
    dip = {"channel": 2, "type": "DIP", "duration": 120, "value": 196.0, "dvss": 4.0}
    await hass.async_add_executor_job(relay.control, {"pq_event": dip, "system_event": "TIMECHANGED"})
    await wait_for(lambda: STATE_UNKNOWN not in (hass.states.get(voltage).state, hass.states.get(device).state))
    attributes = hass.states.get(voltage).attributes
    assert attributes["event_type"] == "dip"
    assert attributes["duration"] == pytest.approx(0.12)
    assert attributes["voltage"] == pytest.approx(196.0)
    assert attributes["steady_state_change"] == pytest.approx(4.0)
    assert attributes["start"]
    for other in ("channel1", "channel3", "channel4"):
        assert hass.states.get(entity_id(hass, "event", f"SIM00001_{other}_voltage_events")).state == STATE_UNKNOWN
    assert hass.states.get(device).attributes["event_type"] == "clock_changed"

    events_task = entry.runtime_data.events
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert events_task.done()  # stopped before the client closed, so nothing logs a failed request
    assert "Stopped following the events" not in caplog.text
    assert "events" not in " ".join(r.message for r in caplog.records if r.levelname == "WARNING")


async def test_the_events_carry_on_after_an_error(
    hass: HomeAssistant,
    relay_with_passcode: Simulator,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr("custom_components.ion.coordinator.EVENTS_RETRY", 0.5)
    relay = await async_create_client(hass, relay_entry(relay_with_passcode.port, **{CONF_PASSCODE: "12345678"}).data)
    received: list[PowerQualityEvent] = []
    stop_listening = async_dispatcher_connect(
        hass, power_quality_signal("test", "channel1"), callback(lambda event: received.append(event))
    )
    task = hass.async_create_background_task(async_follow_events(hass, "test", relay), "test events")
    try:
        await first_check()
        swell = {"channel": 1, "type": "SWELL", "duration": 40, "value": 262.0, "dvss": 1.0}
        await hass.async_add_executor_job(relay_with_passcode.control, {"pq_event": swell})
        await wait_for(lambda: len(received) == 1)

        # A new passcode: the package doesn't retry that, so the task waits and starts again.
        await hass.async_add_executor_job(relay_with_passcode.control, {"passcode": "87654321"})
        await wait_for(lambda: "Stopped following the events" in caplog.text)
        dip = {"channel": 1, "type": "DIP", "duration": 300, "value": 180.0, "dvss": 2.0}
        await hass.async_add_executor_job(relay_with_passcode.control, {"pq_event": dip})
        await hass.async_add_executor_job(relay_with_passcode.control, {"passcode": "12345678"})
        await wait_for(lambda: len(received) == 2)  # the dip from while it couldn't read
        assert [event.kind.value for event in received] == ["swell", "dip"]
        assert [event.channel for event in received] == ["channel1", "channel1"]
    finally:
        task.cancel()
        await asyncio.wait([task])
        stop_listening()
        await relay.aclose()


def test_the_signals_name_channels_by_id() -> None:
    # The events task sends PowerQualityEvent.channel, a Channel; the entities listen by id.
    assert power_quality_signal("entry", Channel.CHANNEL2) == power_quality_signal("entry", "channel2")
    assert power_quality_signal("entry", "channel2") == "ion_entry_power_quality_channel2"
    with pytest.raises(ChannelError, match='Channels are named, not numbered: write "channel2"'):
        power_quality_signal("entry", 2)  # type: ignore[arg-type]

"""Test fixtures: Home Assistant's own, and the simulated devices from ion-lan-simulator.

The tests that need a device run only when ION_LAN_SIMULATOR names simulator/ion_sim.py in
ion-lan-simulator, a git submodule of ion-lan-python:

    ION_LAN_SIMULATOR=../ion-lan-python/ion-lan-simulator/simulator/ion_sim.py python -m pytest

The simulator speaks the devices' own JSON, which numbers channels and groups ("group_1"), and so
do its test interface (/__sim/control, /__sim/state) and its options (--groups 1,1,1,2). The
integration only sees them through ion-lan, by id: channel1 to channel4, group1 to group4.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest

SIMULATOR = os.environ.get("ION_LAN_SIMULATOR")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> Iterator[None]:
    """Let Home Assistant load this repository's custom_components/ion."""
    yield


class Simulator:
    """A simulated device in a process of its own, on a free local port."""

    def __init__(self, *args: str) -> None:
        assert SIMULATOR
        self.process = subprocess.Popen(
            [sys.executable, SIMULATOR, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        assert self.process.stdout is not None
        self.port = int(json.loads(self.process.stdout.readline())["port"])

    def control(self, actions: dict[str, Any]) -> None:
        """Change the simulated device, through its test interface. Blocking: run it in an executor."""
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/__sim/control", data=json.dumps(actions).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as answer:
            assert answer.status == 200

    def state(self) -> dict[str, Any]:
        """The simulated device's state. Blocking: run it in an executor."""
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/__sim/state", timeout=5) as answer:
            return json.loads(answer.read())

    def commands(self, path: str) -> list[dict[str, Any]]:
        """The commands the simulated relay received on `path`, such as "/api/relays". Blocking."""
        return [command for command in self.state()["commands"] if command["path"] == path]

    def send_as_another_app(self, method: str, path: str, body: dict[str, Any]) -> int:
        """A request from another client, such as the iON app, to the simulated relay's API. The
        integration itself only talks to the relay through ion-lan. Blocking."""
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method=method,
        )
        with urllib.request.urlopen(request, timeout=5) as answer:
            return int(answer.status)

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=5)
        if self.process.stdout is not None:
            self.process.stdout.close()


def _simulator(*args: str) -> Iterator[Simulator]:
    if not SIMULATOR:
        pytest.skip("ION_LAN_SIMULATOR names no simulator script")
    simulator = Simulator(*args)
    try:
        yield simulator
    finally:
        simulator.stop()


@pytest.fixture
def relay(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay as it leaves the factory: each channel a relay group of its own (channel1 in
    group1, and so on), every group on its schedule, channel1 and channel2 on. It refreshes its
    readings every 0.2 s, and its relays and modes settle 0.1 s after a command."""
    yield from _simulator("relay", "--refresh", "0.2", "--apply-delay", "0.1")


@pytest.fixture
def grouped_relay(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay whose channel1, channel2 and channel3 are group1, and channel4 group2."""
    yield from _simulator("relay", "--groups", "1,1,1,2", "--refresh", "0.2", "--apply-delay", "0.1")


@pytest.fixture
def relay_with_overrides(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay whose firmware was built with schedule overrides: a group on its schedule
    takes a switch command, until the schedule's next event."""
    yield from _simulator("relay", "--timetable-overrides", "--refresh", "0.2", "--apply-delay", "0.1")


@pytest.fixture
def starting_relay(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay that has just powered up: it hasn't read its relays yet."""
    yield from _simulator("relay", "--not-ready", "600", "--refresh", "0.2")


@pytest.fixture
def relay_with_passcode(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay that asks for the passcode 12345678."""
    yield from _simulator("relay", "--refresh", "0.2", "--passcode", "12345678")


@pytest.fixture
def hanblue(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated HANblue® on a three-phase meter, that reads the meter every second."""
    yield from _simulator("hanblue", "--refresh", "1")


@pytest.fixture
def single_phase_hanblue(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated HANblue® on a single-phase meter."""
    yield from _simulator("hanblue", "--phases", "1", "--refresh", "1")


def relay_entry(port: int, serial: str = "SIM00001", **data: Any) -> Any:
    """A config entry for a simulated relay on `port`, as the config flow makes it."""
    from homeassistant.const import CONF_HOST, CONF_PORT, CONF_VERIFY_SSL
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.ion.const import CONF_CERTIFICATES, CONF_DEVICE_TYPE, CONF_HTTPS, DEVICE_RELAY, DOMAIN

    return MockConfigEntry(
        domain=DOMAIN, unique_id=serial, title=f"iON Circuits {serial}",
        data={CONF_DEVICE_TYPE: DEVICE_RELAY, CONF_HOST: "127.0.0.1", CONF_PORT: port, CONF_HTTPS: "off",
              CONF_CERTIFICATES: {CONF_VERIFY_SSL: True}, **data},
    )


def hanblue_entry(port: int, device_id: str = "sim-hanblue-0001") -> Any:
    """A config entry for a simulated HANblue® on `port`, as the config flow makes it."""
    from homeassistant.const import CONF_HOST, CONF_PORT
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.ion.const import CONF_DEVICE_TYPE, DEVICE_HANBLUE, DOMAIN

    return MockConfigEntry(
        domain=DOMAIN, unique_id=device_id, title=f"HANblue® {device_id}",
        data={CONF_DEVICE_TYPE: DEVICE_HANBLUE, CONF_HOST: "127.0.0.1", CONF_PORT: port},
    )


async def set_up(hass: Any, entry: Any) -> Any:
    """Add the entry to Home Assistant and set it up."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def translated(error: Any) -> str:
    """The message of a Home Assistant error, after checking that en.json has it, with every
    placeholder filled in."""
    message = str(error)
    assert message != error.translation_key, f"en.json has no message for {error.translation_key}"
    assert "{" not in message, f"a placeholder of {error.translation_key} is missing: {message}"
    return message

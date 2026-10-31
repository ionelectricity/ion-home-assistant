"""Test fixtures: Home Assistant's own, and the simulated devices from the ion-lan repository.

The tests that need a device run only when ION_LAN_SIMULATOR names simulator/ion_sim.py in the
ion-lan repository:

    ION_LAN_SIMULATOR=../ion-lan/simulator/ion_sim.py python -m pytest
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
    """A simulated four-channel relay that refreshes its readings every 0.2 s."""
    yield from _simulator("relay", "--refresh", "0.2", "--apply-delay", "0.1")


@pytest.fixture
def three_phase_relay(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated three-phase relay."""
    yield from _simulator("relay", "--variant", "three_phase", "--refresh", "0.2", "--apply-delay", "0.1")


@pytest.fixture
def locked_relay(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated relay that asks for the passcode 12345678."""
    yield from _simulator("relay", "--refresh", "0.2", "--passcode", "12345678")


@pytest.fixture
def hanblue(socket_enabled: None) -> Iterator[Simulator]:
    """A simulated HANblue that reads its meter every second."""
    yield from _simulator("hanblue", "--refresh", "1")

"""The config flow, against the simulated devices."""

from __future__ import annotations

import socket
from typing import Any

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ion.const import (
    CONF_CA_CERT,
    CONF_CERTIFICATES,
    CONF_DEVICE_TYPE,
    CONF_HTTPS,
    CONF_PASSCODE,
    DEVICE_HANBLUE,
    DEVICE_RELAY,
    DOMAIN,
    HTTPS_OFF,
)

from .conftest import Simulator


async def start(hass: HomeAssistant, device_type: str) -> dict[str, Any]:
    """Open the flow, and choose the kind of device in its menu."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == [DEVICE_RELAY, DEVICE_HANBLUE]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": device_type})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == device_type
    return result


def relay_form(port: int, **more: Any) -> dict[str, Any]:
    return {CONF_HOST: "127.0.0.1", CONF_PORT: port, CONF_HTTPS: HTTPS_OFF, CONF_CERTIFICATES: {}, **more}


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def test_add_a_relay(hass: HomeAssistant, relay: Simulator) -> None:
    result = await start(hass, DEVICE_RELAY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(float(relay.port)))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "iON Smart Relay SIM00001"
    assert result["data"] == {
        CONF_DEVICE_TYPE: DEVICE_RELAY, CONF_HOST: "127.0.0.1", CONF_PORT: relay.port, CONF_HTTPS: HTTPS_OFF,
        CONF_CERTIFICATES: {CONF_VERIFY_SSL: True},
    }
    assert result["result"].unique_id == "SIM00001"

    # The same relay again: refused, and the entry it has keeps its settings.
    result = await start(hass, DEVICE_RELAY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(relay.port))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_a_relay_that_asks_for_its_passcode(hass: HomeAssistant, relay_with_passcode: Simulator) -> None:
    result = await start(hass, DEVICE_RELAY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(relay_with_passcode.port))
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], relay_form(relay_with_passcode.port, **{CONF_PASSCODE: " 12345678 "})
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PASSCODE] == "12345678"


async def test_add_a_hanblue(hass: HomeAssistant, hanblue: Simulator) -> None:
    result = await start(hass, DEVICE_HANBLUE)
    form = {CONF_HOST: "127.0.0.1", CONF_PORT: hanblue.port}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "HANblue sim-hanblue-0001"
    assert result["data"] == {CONF_DEVICE_TYPE: DEVICE_HANBLUE, CONF_HOST: "127.0.0.1", CONF_PORT: hanblue.port}
    assert result["result"].unique_id == "sim-hanblue-0001"


async def test_the_wrong_kind_of_device(hass: HomeAssistant, hanblue: Simulator) -> None:
    result = await start(hass, DEVICE_RELAY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(hanblue.port))
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "wrong_device"}
    assert result["description_placeholders"]["error"]


async def test_errors(hass: HomeAssistant, socket_enabled: None) -> None:
    result = await start(hass, DEVICE_RELAY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(closed_port()))
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**relay_form(80), CONF_HOST: "127.0.0.1/settings"}
    )
    assert result["errors"] == {"base": "invalid_settings"}
    assert "path" in result["description_placeholders"]["error"]
    not_a_certificate = "-----BEGIN CERTIFICATE-----\nnot a certificate\n-----END CERTIFICATE-----"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], relay_form(80, **{CONF_CERTIFICATES: {CONF_CA_CERT: not_a_certificate}})
    )
    assert result["errors"] == {"base": "certificate_files"}
    assert result["type"] is FlowResultType.FORM and result["step_id"] == DEVICE_RELAY


async def test_reauthentication(hass: HomeAssistant, relay_with_passcode: Simulator) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="SIM00001", title="iON Smart Relay SIM00001",
        data={**relay_form(relay_with_passcode.port, **{CONF_PASSCODE: "12345678"}), CONF_DEVICE_TYPE: DEVICE_RELAY},
    )
    entry.add_to_hass(hass)
    await hass.async_add_executor_job(relay_with_passcode.control, {"passcode": "87654321"})
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PASSCODE: "11111111"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PASSCODE: "87654321"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSCODE] == "87654321"
    await hass.async_block_till_done()  # the entry is set up again, with the new passcode
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reconfigure(hass: HomeAssistant, relay: Simulator, hanblue: Simulator) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="SIM00001", title="iON Smart Relay SIM00001",
        data={**relay_form(closed_port()), CONF_DEVICE_TYPE: DEVICE_RELAY},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(hanblue.port))
    assert result["errors"] == {"base": "wrong_device"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], relay_form(relay.port))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == relay.port
    await hass.async_block_till_done()  # the entry is set up again, at the new address
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)

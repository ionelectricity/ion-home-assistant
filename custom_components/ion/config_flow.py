"""Config flow for iON devices: iON Circuits (the iON 4-Circuit Smart Relay) and the HANblue®."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from ion_lan import (
    AsyncSmartRelay,
    AuthenticationError,
    DeviceBusyError,
    DeviceConnectionError,
    DeviceError,
    IonLanError,
    TLSError,
)

from .client import async_create_client
from .const import (
    CONF_CA_CERT,
    CONF_CERTIFICATES,
    CONF_CLIENT_CERT,
    CONF_CLIENT_KEY,
    CONF_DEVICE_TYPE,
    CONF_HTTPS,
    CONF_PASSCODE,
    DEVICE_HANBLUE,
    DEVICE_RELAY,
    DOMAIN,
    HTTPS_AUTO,
    HTTPS_OFF,
    HTTPS_ON,
)

_PEM = TextSelector(TextSelectorConfig(multiline=True))
_PORT = NumberSelector(NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX))

RELAY_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Optional(CONF_PORT): _PORT,
        probatio.Required(CONF_HTTPS, default=HTTPS_AUTO): SelectSelector(
            SelectSelectorConfig(
                options=[HTTPS_AUTO, HTTPS_ON, HTTPS_OFF], translation_key=CONF_HTTPS, mode=SelectSelectorMode.DROPDOWN
            )
        ),
        probatio.Optional(CONF_PASSCODE): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        probatio.Required(CONF_CERTIFICATES): section(
            probatio.Schema(
                {
                    probatio.Required(CONF_VERIFY_SSL, default=True): BooleanSelector(),
                    probatio.Optional(CONF_CA_CERT): _PEM,
                    probatio.Optional(CONF_CLIENT_CERT): _PEM,
                    probatio.Optional(CONF_CLIENT_KEY): _PEM,
                }
            ),
            {"collapsed": True},
        ),
    }
)
HANBLUE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Optional(CONF_PORT): _PORT,
    }
)
PASSCODE_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_PASSCODE): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
)


@dataclass
class _Found:
    unique_id: str
    title: str


def _entry_data(device_type: str, user_input: Mapping[str, Any]) -> dict[str, Any]:
    """The config entry's data from a form: empty fields left out, the port as a whole number."""
    data: dict[str, Any] = {CONF_DEVICE_TYPE: device_type, CONF_HOST: str(user_input[CONF_HOST]).strip()}
    if user_input.get(CONF_PORT):
        data[CONF_PORT] = int(user_input[CONF_PORT])
    if device_type == DEVICE_RELAY:
        data[CONF_HTTPS] = user_input.get(CONF_HTTPS, HTTPS_AUTO)
        if user_input.get(CONF_PASSCODE):
            data[CONF_PASSCODE] = str(user_input[CONF_PASSCODE]).strip()
        certificates = dict(user_input.get(CONF_CERTIFICATES) or {})
        data[CONF_CERTIFICATES] = {
            CONF_VERIFY_SSL: bool(certificates.get(CONF_VERIFY_SSL, True)),
            **{key: str(certificates[key]).strip() for key in (CONF_CA_CERT, CONF_CLIENT_CERT, CONF_CLIENT_KEY)
               if certificates.get(key) and str(certificates[key]).strip()},
        }
    return data


async def _async_find_device(
    hass: Any, data: Mapping[str, Any]
) -> tuple[_Found | None, dict[str, str], dict[str, str]]:
    """Reach the device in `data`: what was found, the form's errors, and their placeholders."""
    try:
        client = await async_create_client(hass, data)
    except TLSError as exc:
        return None, {"base": "certificate_files"}, {"error": str(exc)}
    except (ValueError, TypeError) as exc:
        return None, {"base": "invalid_settings"}, {"error": str(exc)}
    try:
        info = await client.info()
    except AuthenticationError:
        return None, {"base": "invalid_auth"}, {}
    except TLSError as exc:
        return None, {"base": "tls"}, {"error": str(exc)}
    except (DeviceConnectionError, DeviceBusyError) as exc:
        return None, {"base": "cannot_connect"}, {"error": str(exc)}
    except DeviceError as exc:  # it answered, but not as this kind of device
        return None, {"base": "wrong_device"}, {"error": str(exc)}
    except IonLanError as exc:
        return None, {"base": "cannot_connect"}, {"error": str(exc)}
    finally:
        await client.aclose()
    if isinstance(client, AsyncSmartRelay):
        return _Found(info.serial_number, f"iON Circuits {info.serial_number}"), {}, {}
    return _Found(info.device_id, f"HANblue® {info.device_id}"), {}, {}


class IonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an iON Circuits relay or a HANblue®."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which kind of device to add."""
        return self.async_show_menu(step_id="user", menu_options=[DEVICE_RELAY, DEVICE_HANBLUE])

    async def async_step_relay(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add an iON Circuits relay."""
        return await self._async_add(DEVICE_RELAY, RELAY_SCHEMA, user_input)

    async def async_step_hanblue(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a HANblue®."""
        return await self._async_add(DEVICE_HANBLUE, HANBLUE_SCHEMA, user_input)

    async def _async_add(
        self, device_type: str, schema: probatio.Schema, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            data = _entry_data(device_type, user_input)
            found, errors, placeholders = await _async_find_device(self.hass, data)
            if found is not None:
                await self.async_set_unique_id(found.unique_id)
                # The same device at a new address: update the address of the entry it already has.
                self._abort_if_unique_id_configured(
                    updates={key: data[key] for key in (CONF_HOST, CONF_PORT) if key in data}
                )
                return self.async_create_entry(title=found.title, data=data)
        return self.async_show_form(
            step_id=device_type,
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change a device's address, connection or certificates."""
        entry = self._get_reconfigure_entry()
        device_type = entry.data[CONF_DEVICE_TYPE]
        schema = RELAY_SCHEMA if device_type == DEVICE_RELAY else HANBLUE_SCHEMA
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            data = _entry_data(device_type, user_input)
            found, errors, placeholders = await _async_find_device(self.hass, data)
            if found is not None:
                await self.async_set_unique_id(found.unique_id)
                self._abort_if_unique_id_mismatch(reason="another_device")
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or entry.data),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The relay refused its passcode."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the relay's new passcode."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_PASSCODE: str(user_input[CONF_PASSCODE]).strip()}
            found, errors, placeholders = await _async_find_device(self.hass, data)
            if found is not None:
                await self.async_set_unique_id(found.unique_id)
                self._abort_if_unique_id_mismatch(reason="another_device")
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=PASSCODE_SCHEMA,
            errors=errors,
            description_placeholders={"name": entry.title, **placeholders},
        )

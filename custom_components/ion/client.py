"""The clients of the ion-lan package, from a config entry's data."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from ion_lan import AsyncHANblue, AsyncSmartRelay

from .const import (
    CONF_CA_CERT,
    CONF_CERTIFICATES,
    CONF_CLIENT_CERT,
    CONF_CLIENT_KEY,
    CONF_DEVICE_TYPE,
    CONF_HTTPS,
    CONF_PASSCODE,
    DEVICE_RELAY,
    HTTPS_AUTO,
    HTTPS_OFF,
    HTTPS_ON,
)

_HTTPS = {HTTPS_AUTO: None, HTTPS_ON: True, HTTPS_OFF: False}


def _relay(data: Mapping[str, Any]) -> AsyncSmartRelay:
    certificates = data.get(CONF_CERTIFICATES) or {}
    ca_cert = certificates.get(CONF_CA_CERT) or None
    return AsyncSmartRelay(
        data[CONF_HOST],
        port=data.get(CONF_PORT),
        https=_HTTPS[data.get(CONF_HTTPS, HTTPS_AUTO)],
        passcode=data.get(CONF_PASSCODE) or None,
        ca_cert=ca_cert,
        # A CA certificate is always checked; without one, the user can turn the check off.
        verify=True if ca_cert else certificates.get(CONF_VERIFY_SSL, True),
        client_cert=certificates.get(CONF_CLIENT_CERT) or None,
        client_key=certificates.get(CONF_CLIENT_KEY) or None,
    )


async def async_create_client(hass: HomeAssistant, data: Mapping[str, Any]) -> AsyncSmartRelay | AsyncHANblue:
    """A client for the device in `data`.

    It is built in an executor job, because building it loads certificates and
    the system's certificate authorities, which would block the event loop.
    Raises ValueError or TypeError for settings the package refuses, and
    ion_lan.TLSError for certificates it can't load.
    """
    if data[CONF_DEVICE_TYPE] == DEVICE_RELAY:
        return await hass.async_add_executor_job(_relay, data)
    return await hass.async_add_executor_job(partial(AsyncHANblue, data[CONF_HOST], port=data.get(CONF_PORT)))

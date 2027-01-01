"""Constants for the iON integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "ion"
MANUFACTURER: Final = "Semitrónica"

CONF_DEVICE_TYPE: Final = "device_type"
DEVICE_RELAY: Final = "relay"
DEVICE_HANBLUE: Final = "hanblue"

CONF_HTTPS: Final = "https"
HTTPS_AUTO: Final = "auto"
HTTPS_ON: Final = "on"
HTTPS_OFF: Final = "off"
CONF_PASSCODE: Final = "passcode"
CONF_CERTIFICATES: Final = "certificates"
CONF_CA_CERT: Final = "ca_cert"
CONF_CLIENT_CERT: Final = "client_cert"
CONF_CLIENT_KEY: Final = "client_key"

# The relay refreshes its measurements every 3 seconds; the HANblue® reads the meter far less often.
RELAY_SCAN_INTERVAL: Final = timedelta(seconds=5)
HANBLUE_SCAN_INTERVAL: Final = timedelta(seconds=15)

# Seconds a switch command or a mode change may take to show in the relay's readings.
COMMAND_TIMEOUT = 10.0

# Seconds between checks of the relay's event logs, and before following them again after an
# error that the package doesn't retry, such as a refused passcode.
EVENTS_INTERVAL = 5.0
EVENTS_RETRY = 60.0

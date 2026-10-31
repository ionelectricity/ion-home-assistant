# iON for Home Assistant

A [Home Assistant](https://www.home-assistant.io/) integration for the iON Smart Relay and the HANblue meter reader, over your local network. It needs neither MQTT nor Node-RED, and it keeps working without an internet connection. It reaches the devices through the [ion-lan](https://github.com/ionelectricity/ion-lan) Python package, so when the devices' local API changes, the package changes and your entities stay the same.

With it, Home Assistant can:

- show each circuit's voltage, current, power and energy, and use the energy counters in the Energy dashboard;
- switch the relay's channels, and choose whether each one follows its timetable;
- fire events for voltage dips, swells, interruptions and rapid voltage changes, to start automations;
- read the electricity meter through a HANblue: power, energy per tariff, each phase, and the meter's own breaker.

## Requirements

- Home Assistant 2026.10 or newer.
- An iON Smart Relay or a HANblue on the same network as Home Assistant, at a fixed IP address. Give it a DHCP reservation in your router. Names that end in `.local` work too, but they don't resolve on every network.
- The ion-lan package on PyPI. Home Assistant installs it by itself when it loads the integration.

<!-- TODO(sampaio96): ion-lan isn't on PyPI yet, so Home Assistant can't install it. Publish it first, then remove this note. -->

## Install

With [HACS](https://hacs.xyz/):

1. In HACS, open the menu at the top right and choose **Custom repositories**.
2. Add `https://github.com/ionelectricity/ion-home-assistant` with the type **Integration**.
3. Find **iON** in HACS, download it, and restart Home Assistant.

By hand: copy the folder `custom_components/ion` from this repository into the `custom_components` folder of your Home Assistant configuration, next to `configuration.yaml`, and restart Home Assistant.

## Add a device

Go to **Settings → Devices & services → Add integration**, search for **iON**, and choose the kind of device.

**iON Smart Relay.** Enter its IP address. The other fields are optional:

- **Port**: only when the relay doesn't use the usual one (443 for HTTPS, 80 for plain HTTP).
- **HTTPS**: **Detect** uses HTTPS, or plain HTTP when nothing answers on the HTTPS port. A certificate that Home Assistant doesn't trust is an error, never a reason to fall back to plain HTTP.
- **Passcode**: the relay's 8-digit passcode, if it asks for one.
- **Certificates**, a section that starts closed: the certificate authority that signed the relay's HTTPS certificate, and a client certificate and its key for a relay that only accepts clients with one. Paste each as PEM text, from `-----BEGIN` to `-----END`. Without a certificate authority, the relay's certificate must be signed by one that Home Assistant's system trusts, unless you turn the check off.

<!-- TODO(sampaio96): say where installers get the certificate authority and the client certificates. -->

**HANblue.** Enter its IP address, and its port if it doesn't use 80.

Home Assistant checks that the device answers, and names it after its serial number (relay) or its device ID (HANblue). Adding a device that is already set up updates its address instead of adding it twice.

Later, **Reconfigure** in the device's menu changes the address, the HTTPS setting, the passcode and the certificates. When a relay refuses its passcode, Home Assistant asks for the new one on the **Devices & services** page. A relay that starts asking for a client certificate needs **Reconfigure** instead, since that request only asks for a passcode.

## iON Smart Relay

Home Assistant reads the relay every 5 seconds; the relay refreshes its measurements every 3. Its entities, on a relay with four single-phase channels:

| Entity | For each channel | Notes |
|---|---|---|
| Sensors | Voltage, current, power, power factor, energy imported, energy exported | Power is negative while a circuit exports, from a solar inverter for example. |
| Sensors, disabled at first | Apparent power, voltage THD, current THD | Turn them on in the entity's settings. THD is the total harmonic distortion, in %. |
| Switch | **Channel 1** to **Channel 4** | Closes or opens the channel's relay. |
| Select | **Channel 1 mode** to **Channel 4 mode** | **Manual** or **Timetable**: see below. |
| Event | **Channel 1 voltage events** to **Channel 4 voltage events** | See [Events](#events). |

And for the relay as a whole: **Total power**, **Total energy imported**, **Total energy exported** and **Frequency** sensors, a **Device events** event entity, and a **Stale measurements** binary sensor. That one is a diagnostic: it turns on when the relay's measurements are more than 30 seconds old, which points to a fault inside the relay.

A three-phase relay switches its channels together, so it has one switch, named like the device, and one **Mode** select. Its sensors and voltage events are per phase, **L1** to **L3**, and it adds **Neutral current**, **Neutral voltage** and **Neutral voltage events**.

### Manual and timetable modes

Each channel either follows the timetable stored in the relay, or takes switch commands (manual mode). A channel that follows its timetable would ignore a switch command, so the switch refuses it and says to set the channel's mode to **Manual** first. Back on **Timetable**, the channel returns to the state its timetable gives it.

After a mode change, the relay needs 3 seconds before it takes a switch command, so a switch right after a mode change waits for the rest of them. A switch waits until the relay reports the change, and fails after 10 seconds if the relay doesn't move. A channel held by its protection doesn't move.

An automation that switches a channel can set its mode first:

```yaml
actions:
  - action: select.select_option
    target:
      entity_id: select.ion_smart_relay_12345678_channel_2_mode
    data:
      option: manual
  - action: switch.turn_on
    target:
      entity_id: switch.ion_smart_relay_12345678_channel_2
```

Use your own entity IDs, from each entity's settings.

### Energy dashboard

The energy sensors are counters that only grow, in kWh. In **Settings → Dashboards → Energy**, add a channel's **energy imported** sensor as an individual device, or the relay's **Total energy imported** as grid consumption if the relay measures the whole installation. A channel with a solar inverter goes under solar production, with its **energy exported** sensor.

## Events

The relay logs every voltage event, power-up and clock change. Home Assistant checks the logs every 5 seconds and fires each event on an event entity, starting from the moment it sets the relay up: earlier events aren't replayed. Relay changes aren't events here, because the switches already show them.

**Voltage events**, one entity per channel (per phase on a three-phase relay). The event types follow IEC 61000-4-30: `interruption`, `dip`, `swell`, `rapid_voltage_change`, and `other` for a type the integration doesn't know. Each event has these attributes:

| Attribute | |
|---|---|
| `start` | When the event began, in ISO 8601. |
| `duration` | Seconds. |
| `voltage` | V: the residual voltage of a dip or an interruption, the peak of a swell, the largest change of a rapid voltage change. |
| `steady_state_change` | V, between the steady voltages before and after the event. |

**Device events**, one entity per relay: `power_up`, `clock_changed`, `clock_synchronized` and `other`, with the attributes `time` (when the relay logged it, by its own clock) and, when the relay logged them, `clock_before` and `clock_after`.

If Home Assistant can't read the logs for a reason that waiting won't fix, such as a refused passcode, it logs a warning, tries again a minute later, and carries on after the last event it fired.

An automation that sends a notification on a dip or an interruption:

```yaml
triggers:
  - trigger: state
    entity_id: event.ion_smart_relay_12345678_channel_1_voltage_events
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type in ['interruption', 'dip'] }}"
actions:
  - action: notify.notify
    data:
      message: >-
        Channel 1: {{ trigger.to_state.attributes.event_type }} for
        {{ trigger.to_state.attributes.duration }} s, down to
        {{ trigger.to_state.attributes.voltage }} V.
```

## HANblue

The HANblue reads the electricity meter every 10 seconds or more, and Home Assistant reads the HANblue every 15 seconds. Meters differ, so the HANblue gets a sensor for each value its meter reports when you add it:

- for the meter as a whole: **Power**, **Reactive power**, **Apparent power**, **Current**, **Power factor**, **Frequency**, **Neutral current**, **Energy imported**, **Energy exported**, **Reactive energy imported**, **Reactive energy exported** and **Active tariff**;
- for each phase: **L1 voltage**, **L1 current** and **L1 power**, and the same for L2 and L3 on a three-phase meter;
- for each tariff: **Tariff 1 energy imported** and **Tariff 1 energy exported**, and so on. Meters keep six tariffs, and the ones your contract doesn't use read zero, so those start disabled.

A value the meter starts reporting later gets its sensor after you reload the integration. The **Supply** binary sensor is on while the meter's own breaker lets power through.

Just after it starts, a HANblue has no meter reading yet. Home Assistant then retries the setup until it has one.

In the Energy dashboard, use **Energy imported** for grid consumption and **Energy exported** for return to grid. To price each tariff differently, add each tariff's sensors instead.

## Not included

Harmonics, the relay's timetables and settings, the HANblue's settings, and firmware updates.

## Logs

To see what the integration and the package do, add this to `configuration.yaml` and restart:

```yaml
logger:
  logs:
    custom_components.ion: debug
    ion_lan: debug
```

## Tests

The tests use [pytest-homeassistant-custom-component](https://github.com/MatthieuDartiailh/pytest-homeassistant-custom-component), which needs Python 3.14, and the simulated devices in the ion-lan repository:

```sh
python3.14 -m venv .venv
.venv/bin/pip install pytest-homeassistant-custom-component -e ../ion-lan/python
ION_LAN_SIMULATOR=../ion-lan/simulator/ion_sim.py .venv/bin/python -m pytest
```

Without `ION_LAN_SIMULATOR`, the tests that need a device are skipped.

## Licence

[GNU Affero General Public License v3.0](LICENSE).

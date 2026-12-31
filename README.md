# iON for Home Assistant

A [Home Assistant](https://www.home-assistant.io/) integration for iON Circuits (the iON 4-Circuit Smart Relay) and the HANblue® meter reader, over your local network. It needs neither MQTT nor Node-RED, and it keeps working without an internet connection. It reaches the devices through ion-lan, the Python package from [ion-lan-python](https://github.com/ionelectricity/ion-lan-python), so when the devices' local API changes, the package changes and your entities stay the same. [The package's README](https://github.com/ionelectricity/ion-lan-python#readme) describes what the devices report and how they behave.

With it, Home Assistant can:

- show each channel's voltage, current, power and energy, and use the energy counters in the Energy dashboard;
- switch the relay's groups of channels, choose what drives each group (its schedule, switch commands or demand management), and release a group that a protection locked;
- fire events for voltage dips, swells, interruptions and rapid voltage changes, to start automations;
- read the electricity meter through a HANblue®: power, energy per tariff, each phase, and the meter's own breaker.

## Requirements

- Home Assistant 2026.10 or newer.
- An iON Circuits relay or a HANblue® on the same network as Home Assistant, at a fixed IP address. Give it a DHCP reservation in your router. Names that end in `.local` work too, but they don't resolve on every network.
- The ion-lan package, version 0.3.0, on PyPI. Home Assistant installs it by itself when it loads the integration.

<!-- TODO(sampaio96): ion-lan isn't on PyPI yet, so Home Assistant can't install it. Publish it first, then remove this note. -->

## Install

With [HACS](https://hacs.xyz/):

1. In HACS, open the menu at the top right and choose **Custom repositories**.
2. Add `https://github.com/ionelectricity/ion-home-assistant` with the type **Integration**.
3. Find **iON** in HACS, download it, and restart Home Assistant.

By hand: copy the folder `custom_components/ion` from this repository into the `custom_components` folder of your Home Assistant configuration, next to `configuration.yaml`, and restart Home Assistant.

Coming from version 0.2? Its entity IDs and names changed: see [Upgrading from 0.2](#upgrading-from-02).

## Add a device

Go to **Settings → Devices & services → Add integration**, search for **iON**, and choose the kind of device: **iON Circuits** or **HANblue® meter reader**.

**iON Circuits.** Enter the relay's IP address. The other fields are optional:

- **Port**: only when the relay doesn't use the usual one (443 for HTTPS, 80 for plain HTTP).
- **HTTPS**: **Detect** uses HTTPS, or plain HTTP when nothing answers on the HTTPS port. A certificate that Home Assistant doesn't trust is an error, never a reason to fall back to plain HTTP.
- **Passcode**: the relay's 8-digit passcode, if it asks for one.
- **Certificates**, a section that starts closed: the certificate authority that signed the relay's HTTPS certificate, and a client certificate and its key for a relay that only accepts clients with one. Paste each as PEM text, from `-----BEGIN` to `-----END`. Without a certificate authority, the relay's certificate must be signed by one that Home Assistant's system trusts, unless you turn the check off.

<!-- TODO(sampaio96): say where installers get the certificate authority and the client certificates. -->

**HANblue®.** Enter its IP address, and its port if it doesn't use 80.

Home Assistant checks that the device answers, and names it after its serial number (relay) or its device ID (HANblue®). Adding a device that is already set up updates its address instead of adding it twice.

Later, **Reconfigure** in the device's menu changes the address, the HTTPS setting, the passcode and the certificates. When a relay refuses its passcode, Home Assistant asks for the new one on the **Devices & services** page. A relay that starts asking for a client certificate needs **Reconfigure** instead, since that request only asks for a passcode.

## iON Circuits

The relay measures four channels, `channel1` to `channel4`, and switches them in **relay groups**, `group1` to `group4`: each channel is in one group, the channels of a group switch together, and each group has one mode. An installer sets the groups up in the iON app; as the relay leaves the factory, each channel is a group of its own (`channel1` in `group1`, and so on). So Home Assistant shows measurements per channel, and switches and modes per group, for the groups that exist. It names channels and groups by these ids, as the ion-lan package does, in entity names, entity IDs, attributes and messages.

Home Assistant reads the relay every 5 seconds; the relay refreshes its measurements every 3. Its entities, for a relay with the serial number 12345678:

| Entity | For each channel | Notes |
|---|---|---|
| Sensors | **channel1 voltage**, current, power, power factor, energy imported, energy exported | `sensor.ion_circuits_12345678_channel1_voltage`, `..._channel1_current`, `..._channel1_power`, and so on. Power is negative while a channel exports, from a solar inverter for example. |
| Sensors, disabled at first | **channel1 apparent power**, voltage THD, current THD | Turn them on in the entity's settings. THD is the total harmonic distortion, in %. |
| Event | **channel1 voltage events** | `event.ion_circuits_12345678_channel1_voltage_events`. See [Events](#events). |

| Entity | For each relay group | Notes |
|---|---|---|
| Switch | **group1 (channel1, channel2, channel3)** | Closes or opens the relays of the group's channels. Its `channels` attribute lists their ids: `["channel1", "channel2", "channel3"]`. Its entity ID leaves them out: `switch.ion_circuits_12345678_group1`. |
| Select | **group1 mode** | `select.ion_circuits_12345678_group1_mode`: **Schedule**, **Manual override** or **Demand management**. See [Modes](#modes). |
| Sensor | **group1 reported mode** | `sensor.ion_circuits_12345678_group1_reported_mode`: what drives the group, as the relay reports it, with the attributes `cause` and `pending_mode`. |
| Binary sensor | **group1 locked** | `binary_sensor.ion_circuits_12345678_group1_locked`: a problem sensor, on while the group is locked. See [Locked groups](#locked-groups). |
| Button | **Release group1** | `button.ion_circuits_12345678_release_group1`: releases a locked group. |

And for the relay as a whole: **Total power**, **Total energy imported**, **Total energy exported** and **Frequency** sensors, a **Device events** event entity, and a **Stale measurements** binary sensor. That one is a diagnostic: it turns on when the relay's measurements are more than 30 seconds old, which points to a fault inside the relay. Their entity IDs follow their names too, such as `sensor.ion_circuits_12345678_total_power`.

These are the entity IDs Home Assistant makes when you add the relay. An entity it adds for the first time to a relay that is in an area by then, such as one of a group the relay didn't have when you added it, gets the area's name in front: `switch.garage_ion_circuits_12345678_group3`. Each entity's settings show its entity ID.

When an installer regroups the channels, Home Assistant notices it at the next reading, logs the new groups, such as `group1 (channel1, channel2, channel3); group2 (channel4)`, and sets the relay up again: a group that is gone loses its entities, a group that comes back gets them back with their entity IDs and settings, a new group gets its own, and a group whose channels changed keeps its entity IDs under its new name. A channel moved between two groups that both stay shows within a minute, since the relay's group map is read again every minute. A command for a group that is gone fails with a message that says so, and sends nothing.

### Modes

The mode says what drives a group. **group1 mode** chooses one of three:

| Option | Value | What drives the group |
|---|---|---|
| Schedule | `schedule` | The schedule stored in the relay. |
| Manual override | `manual_override` | Home Assistant, or whoever switches it: the group takes switch commands. |
| Demand management | `managed` | The relay's demand management, within the limits it was given. |

**group1 reported mode** shows what the relay reports. Besides the three above, it can be:

| State | Value | |
|---|---|---|
| Schedule override | `schedule_override` | A switch command on top of the schedule, until the schedule's next event. Only on firmware built for it. The select shows **Schedule**. |
| Internal timetable | `timetable` | The relay's measuring chip follows a timetable of its own, and takes no command meanwhile: a mode change fails after 10 seconds. |
| Local control | `local_control` | Someone switched the group by hand on the panel. Locked. |
| Fault | `fault` | A protection tripped. Locked. |

A mode the integration doesn't know shows as unknown. The select shows unknown too while the group is locked or on the internal timetable, since neither is a mode to choose. The attribute `cause` says why demand management acted, such as `demandcontrol` or `energycredit`, or which protection tripped, such as `overvoltage`, `undervoltage`, `maxcurrent` or `maxtemperature`. While a mode change is under way, `pending_mode` holds the mode it goes to, and the select already shows it.

The relay takes switch commands for a group only in manual override (and during a schedule override). So the switch of a group on its schedule or under demand management refuses a command before sending it, and says to set the group's mode to **Manual override** first: "group2 takes switch commands only in manual override, so the relay would ignore this one. Set group2 mode to Manual override first". It refuses it too while a mode change is under way. Back on **Schedule**, the group returns to the state its schedule gives it.

After a mode change, the relay needs 3 seconds before it takes a switch command, so a switch right after a mode change waits for the rest of them. A switch waits until the relay reports the change, and fails after 10 seconds if the relays don't move; the relay keeps the command and may still carry it out. A mode change waits the same way until the relay reports the new mode.

An automation that switches a group can set its mode first:

```yaml
actions:
  - action: select.select_option
    target:
      entity_id: select.ion_circuits_12345678_group2_mode
    data:
      option: manual_override
  - action: switch.turn_on
    target:
      entity_id: switch.ion_circuits_12345678_group2
```

Use your own entity IDs, from each entity's settings.

### Locked groups

A group is locked when a protection tripped (`fault`) or when someone switched it by hand on the panel (`local_control`). **group1 locked** turns on, and the group takes no switch command and no mode, not even manual override.

Only **Release group1** releases it: the group goes to manual override, with its relays as they are, and then takes switch commands and other modes again. **group1 mode** refuses every mode while the group is locked, so that an automation that puts every group in manual override can't clear a protection trip by the way. Find out why the group locked before releasing it: a protection trips for a reason. On a group that isn't locked, the button says so and leaves its mode as it is.

An automation that sends a notification when a group locks:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.ion_circuits_12345678_group1_locked
    to: "on"
actions:
  - action: notify.notify
    data:
      message: >-
        group1 is locked: {{ states('sensor.ion_circuits_12345678_group1_reported_mode') }}
        {{ state_attr('sensor.ion_circuits_12345678_group1_reported_mode', 'cause') or '' }}.
```

### Energy dashboard

The energy sensors are counters that only grow, in kWh. In **Settings → Dashboards → Energy**, add a channel's **energy imported** sensor, such as **channel1 energy imported**, as an individual device, or the relay's **Total energy imported** as grid consumption if the relay measures the whole installation. A channel with a solar inverter goes under solar production, with its **energy exported** sensor.

## Events

The relay logs every voltage event, power-up and clock change. Home Assistant checks the logs every 5 seconds and fires each event on an event entity, starting from the moment it sets the relay up: earlier events aren't replayed. Relay changes aren't events here, because the switches already show them.

**Voltage events**, one entity per channel, such as **channel1 voltage events**. The event types follow IEC 61000-4-30: `interruption`, `dip`, `swell`, `rapid_voltage_change`, and `other` for a type the integration doesn't know. Each event has these attributes:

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
    entity_id: event.ion_circuits_12345678_channel1_voltage_events
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type in ['interruption', 'dip'] }}"
actions:
  - action: notify.notify
    data:
      message: >-
        channel1: {{ trigger.to_state.attributes.event_type }} for
        {{ trigger.to_state.attributes.duration }} s, down to
        {{ trigger.to_state.attributes.voltage }} V.
```

## HANblue®

The HANblue® reads the electricity meter every 10 seconds or more, and Home Assistant reads the HANblue® every 15 seconds. Meters differ, so the HANblue® gets a sensor for each value its meter reports when you add it:

- for the meter as a whole: **Power**, **Reactive power**, **Apparent power**, **Current**, **Power factor**, **Frequency**, **Neutral current**, **Energy imported**, **Energy exported**, **Reactive energy imported**, **Reactive energy exported** and **Active tariff**;
- for each phase: **L1 voltage**, **L1 current**, **L1 power** and **L1 power factor**, and the same for L2 and L3 on a three-phase meter;
- for each tariff: **Tariff 1 energy imported** and **Tariff 1 energy exported**, and so on. Meters keep six tariffs, and the ones your contract doesn't use read zero, so those start disabled.

A value the meter starts reporting later gets its sensor after you reload the integration. The **Supply** binary sensor is on while the meter's own breaker lets power through.

Just after it starts, a HANblue® has no meter reading yet. Home Assistant then retries the setup until it has one.

In the Energy dashboard, use **Energy imported** for grid consumption and **Energy exported** for return to grid. To price each tariff differently, add each tariff's sensors instead.

## Not included

Harmonics; what belongs to installation and maintenance, which the iON app or the device's own web page does: grouping the relay's channels, its schedules, protection limits and settings, the settings of the HANblue®, and firmware updates. The relay's firmware doesn't yet let a client manage its HTTPS certificate or find the devices on the network, so neither is here.

## Logs

To see what the integration and the package do, add this to `configuration.yaml` and restart:

```yaml
logger:
  logs:
    custom_components.ion: debug
    ion_lan: debug
```

## Upgrading from 0.2

Version 0.3 runs on ion-lan 0.3, which names channels and relay groups by id (`channel1` to `channel4`, `group1` to `group4`) instead of numbering them, and the integration follows wherever you read or write them. It also uses the products' December names, iON Circuits and HANblue®.

Version 0.2 had no users yet, so 0.3 migrates nothing. Upgraded in place, the relay's device takes its new name (unless you renamed it), its entry keeps its 0.2 title (iON Smart Relay 12345678) until you rename it, and the entities of the relay as a whole keep their entity IDs. The channel and group entities are new: they get the entity IDs below, with the area's name in front if the relay is in an area (`switch.garage_ion_circuits_12345678_group1`), and their 0.2 entities stay, as no longer provided. To start clean, delete the relay in **Settings → Devices & services** and add it again. Either way, change automations, scripts and dashboards to the new entity IDs.

For a relay with the serial number 12345678, whose `group1` holds `channel1` to `channel3`, as each version names it when the relay is added:

| | 0.2 | 0.3 |
|---|---|---|
| Device | iON Smart Relay 12345678, model iON Smart Relay | iON Circuits 12345678, model iON 4-Circuit Smart Relay |
| Channel sensors | Channel 1 voltage, `sensor.ion_smart_relay_12345678_channel_1_voltage` | channel1 voltage, `sensor.ion_circuits_12345678_channel1_voltage` |
| Voltage events | Channel 1 voltage events, `event.ion_smart_relay_12345678_channel_1_voltage_events` | channel1 voltage events, `event.ion_circuits_12345678_channel1_voltage_events` |
| Group switch | Group 1: channels 1, 2, 3, `switch.ion_smart_relay_12345678_group_1` | group1 (channel1, channel2, channel3), `switch.ion_circuits_12345678_group1` |
| Its `channels` attribute | `[1, 2, 3]` | `["channel1", "channel2", "channel3"]` |
| Mode select | Group 1 mode, `select.ion_smart_relay_12345678_group_1_mode` | group1 mode, `select.ion_circuits_12345678_group1_mode` |
| Reported mode | Group 1 reported mode, `sensor.ion_smart_relay_12345678_group_1_reported_mode` | group1 reported mode, `sensor.ion_circuits_12345678_group1_reported_mode` |
| Locked | Group 1 locked, `binary_sensor.ion_smart_relay_12345678_group_1_locked` | group1 locked, `binary_sensor.ion_circuits_12345678_group1_locked` |
| Release | Release group 1, `button.ion_smart_relay_12345678_release_group_1` | Release group1, `button.ion_circuits_12345678_release_group1` |
| The relay as a whole | Total power, `sensor.ion_smart_relay_12345678_total_power`, and so on | The same names: `sensor.ion_circuits_12345678_total_power`, and so on |
| Unique IDs | `12345678_1_voltage`, `12345678_group_1_relay` | `12345678_channel1_voltage`, `12345678_group1_relay` |
| Messages | "Group 2 is locked: ..." | "group2 is locked: ..." |
| Adding a device | **iON Smart Relay** or **HANblue meter reader** | **iON Circuits** or **HANblue® meter reader** |
| Package | ion-lan 0.2.0 | ion-lan 0.3.0, from ion-lan-python |

The entities of the HANblue® keep their names, entity IDs and unique IDs: phases (L1 to L3) and tariffs (1 to 6) keep their numbers, as in ion-lan.

## Tests

The tests use [pytest-homeassistant-custom-component](https://github.com/MatthieuDartiailh/pytest-homeassistant-custom-component), which needs Python 3.14, and the simulated devices of ion-lan-simulator, a git submodule of [ion-lan-python](https://github.com/ionelectricity/ion-lan-python). They need ion-lan 0.3.0, which is on a branch of ion-lan-python until ion-lan-python#2 and #3 are merged: clone that branch, with its submodule.

```sh
git clone --recurse-submodules -b marathon/open-github-issues-lan-drivers-product-names \
  https://github.com/ionelectricity/ion-lan-python.git ../ion-lan-python
python3.14 -m venv .venv
.venv/bin/pip install pytest-homeassistant-custom-component ruff -e ../ion-lan-python
# Again with Home Assistant's own pins, which pip doesn't apply by itself:
.venv/bin/pip install -c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt \
  pytest-homeassistant-custom-component
ION_LAN_SIMULATOR=../ion-lan-python/ion-lan-simulator/simulator/ion_sim.py .venv/bin/python -m pytest
```

Without the pins, a newer Bluetooth library than Home Assistant's can break the test harness before any test runs. Without `ION_LAN_SIMULATOR`, the tests that need a device are skipped. Home Assistant reports blocking calls in its event loop only in its log: add `-o log_cli=true --log-cli-level=WARNING` and look for "Detected blocking call". Lint with `.venv/bin/ruff check custom_components tests`.

## Licence

[GNU Affero General Public License v3.0](LICENSE).

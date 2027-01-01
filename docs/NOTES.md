# Notes

## Moving to ion-lan 0.3.0: channels and groups by id (December 2026)

Branch `marathon/integration-ion-home-assistant`, unit `open-github-issues/integration-ion-home-assistant` of the December marathon. ion-lan was split on 2026-12-29: the Python package is now [ion-lan-python](https://github.com/ionelectricity/ion-lan-python) (still `ion-lan` on PyPI and `ion_lan` to import), and the simulator and fixtures are ion-lan-simulator, a git submodule of it. ion-lan 0.3.0 names channels and relay groups by id, never by number ([ion-lan#7](https://github.com/ionelectricity/ion-lan/issues/7)): `Channel` and `Group` str enums, `reading.channels` and `reading.groups` as read-only mappings keyed by id, and ids in every field and error. Its messages name the products iON Circuits (the iON 4-Circuit Smart Relay) and HANblue®. 0.3.0 isn't merged yet: it is ion-lan-python#2, with #3 (the product names) on top, and this branch is built and tested against #3's branch.

### What changed

**Dependency.** `manifest.json`: `ion-lan==0.3.0`, and the integration's version 0.3.0.

**The 0.3 API.** Every loop over a reading's channels or groups, or over `read_groups()`, goes over `.values()`, since iterating a mapping gives its ids, except two that want the ids: the voltage-event entities, one per channel id (`event.py`), and the ids of the groups that exist (`_async_remove_gone_groups`). Groups are looked up by id (`groups.get(group_id)`, None for a group that is gone), and so are channels: `ChannelSensor` read `channels[channel - 1]` and the frequency sensor `channels[0]`, and they now read `channels[channel_id]` and `channels[Channel.CHANNEL1]` (the relay measures the frequency per channel, and the sensor shows channel1's, as before). `GroupLayout`, which the coordinator compares to notice a regroup, is `(("group1", ("channel1", "channel2", "channel3")), ("group2", ("channel4",)))`. `power_quality_signal` takes a channel id: the events task passes `PowerQualityEvent.channel`, each entity its own id, and `Channel(channel)` refuses a number with `ChannelError`. `_async_remove_gone_groups` matches the first part of a unique ID against the four group ids, so a channel's entities (`channel3_voltage`) are never taken for a group's, and neither are 0.2's (`group_3_relay`). `test_new_groups` checks this with the registry's remove events: the entities alone can't show a wrong removal, since Home Assistant 2026.10 restores a removed entity, with its entity ID, name, area and other settings, as soon as the reload adds its unique ID again. For the same reason, a group that comes back after a regroup gets its old entities back, settings included. `RelayModeError.groups` and `CommandTimeoutError.groups` hold ids now; the integration doesn't read them, since each command is for the entity's own group, which names the message. `RelayChanged`, whose `before` and `after` are mappings now, isn't used: the switches show relay changes.

**Ids for the user.** Everything a user reads or writes names channels and groups by their ids, verbatim, as the ion-lan command line prints them (decided by the lead, as in the package and the other drivers):

| | 0.2 | 0.3 |
|---|---|---|
| Unique IDs | `<serial>_1_voltage`, `<serial>_group_1_relay` | `<serial>_channel1_voltage`, `<serial>_group1_relay` |
| Names | "Channel 1 voltage", "Group 1: channels 1, 2, 3", "Group 4: channel 4", "Group 1 mode", "Release group 1" | "channel1 voltage", "group1 (channel1, channel2, channel3)", "group4 (channel4)", "group1 mode", "Release group1" |
| Entity IDs | `switch.ion_smart_relay_<serial>_group_1`, `sensor.ion_smart_relay_<serial>_channel_1_voltage` | `switch.ion_circuits_<serial>_group1`, `sensor.ion_circuits_<serial>_channel1_voltage` |
| The switch's `channels` | `[1, 2, 3]` | `["channel1", "channel2", "channel3"]` |
| Messages | "Group 2 is locked: ...", "Set Group 3 mode to Manual override first" | "group2 is locked: ...", "Set group3 mode to Manual override first" |
| Regroup log | "Now Group 1: channels 1, 2, 3; Group 2: channel 4" | "Now group1 (channel1, channel2, channel3); group2 (channel4)" |

The names are translation strings with the ids as placeholders (`"{group} mode"`, `"{group} ({channels})"`), so no name is built in code. One string now serves a group of one channel or of several: `group_relay_one_channel` ("channel 4" against "channels 1, 2, 3") is gone. The switch's `suggested_object_id` is its group id, so its entity ID leaves the channels out and survives a regroup, as in 0.2. Home Assistant shows the names as written, starting with a lowercase id. The phases (L1 to L3) and tariffs (Tariff 1 to 6) of the HANblue® keep their numbers, as in ion-lan 0.3.

**Product names.** The relay's device is "iON Circuits <serial>", model "iON 4-Circuit Smart Relay". The config flow offers "iON Circuits" and "HANblue® meter reader", and titles the entries "iON Circuits <serial>" and "HANblue® <device ID>". The strings, docstrings and comments say HANblue®, and no string calls a channel or a group a circuit (a test checks en.json).

**The device of a HANblue® keeps the name "HANblue <device ID>", without the ®.** The brief allowed "HANblue® <id>" on the understanding that the entity IDs stay `hanblue_<id>`. They don't: Home Assistant's `slugify()` writes ® as "(r)", so the device "HANblue® sim-hanblue-0001" would give `sensor.hanblue_r_sim_hanblue_0001_power`. The closest that keeps them is the model "HANblue®", the entry's title "HANblue® <device ID>" (titles don't go into entity IDs), and the device's name without the ®. So the 35 entities of the simulated meter have the same unique IDs, entity IDs and names as in 0.2 (compared in a dump of both versions; `test_hanblue.py` checks three entity IDs).

**No migration.** 0.2 has no users, so unique IDs aren't migrated. `test_upgrade.py` sets a relay up over 0.2's registry entries: the device takes its new name, and the entry keeps its title; the relay-wide entities, whose unique IDs didn't change, keep their entity IDs; the channel and group entities are new, and their 0.2 entities stay as no longer provided, untouched by a regroup. Home Assistant 2026.10 puts the area's name in front of a new entity's ID when the device is in an area (`switch.garage_ion_circuits_sim00001_group1`). The README's "Upgrading from 0.2" says this, and to delete and add the relay again to start clean.

**Messages.** Home Assistant drops the last full stop of a translated exception message (`async_get_exception_message` in `helpers/translation.py`), so the tests compare the messages without it.

**The test environment.** pytest-homeassistant-custom-component 0.13.375 pins Home Assistant 2026.10.4, but not the Bluetooth libraries that Home Assistant pins in its `package_constraints.txt`. A fresh install got habluetooth 10.0.1, whose `habluetooth.util` has no `recover_adapter`, which the harness patches for every test: every test errored at setup. Installing again with Home Assistant's constraints gives habluetooth 7.1.2, and the tests run. The README and the commands below do that.

### How to test

```sh
git clone --recurse-submodules -b marathon/open-github-issues-lan-drivers-product-names \
  https://github.com/ionelectricity/ion-lan-python.git ../ion-lan-python
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component ruff -e ../ion-lan-python
uv pip install --python .venv/bin/python -c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt \
  pytest-homeassistant-custom-component ruff -e ../ion-lan-python
ION_LAN_SIMULATOR=../ion-lan-python/ion-lan-simulator/simulator/ion_sim.py .venv/bin/python -m pytest -q -p no:cacheprovider \
  -o log_cli=true --log-cli-level=WARNING | grep -c "Detected blocking call"   # 0
.venv/bin/ruff check custom_components tests
git grep -nIiE "smart.?relay|contactor|central|circuit|kiosk|\bhub\b|ion-lan[^-]|group\(|channel\(|\[0\]"
```

The README has the same with pip. ion-lan-simulator is a private repository for now: cloning the submodule needs read access to it, and without the simulator the tests that need a device are skipped. The repository doesn't use `ruff format` (14 of its 21 Python files on main aren't in that format), so only `ruff check` gates. The last line is the leftover scan from the marathon's brief (which also looks for the internal codename); its hits are the product's full name, ion-lan's class names, the relay's own JSON in the tests, and these notes.

### Status

- 2026-12-31 17:40: branch created from main (4b32e87). Before any change: on ion-lan 0.2.0 (the archived ion-lan at da4e35d, with its simulator), 29 tests pass in 58 s; on ion-lan 0.3.0, 19 fail and 10 pass.
- 2026-12-31 17:54: the code and the tests on 0.3 (95721c5). 18:03: the README (7adae2d). 18:08: these notes (0f71d6e).
- 2026-12-31 18:10: 33 tests pass. The README's pip commands, in a fresh venv, pass the same 33.
- 2026-12-31 18:35: fixes from an independent behavioural review of the branch, which found no bug in the code (f2392ab): the regroup test watches the registry's removals (it now fails if `_async_remove_gone_groups` removes a channel's entities, which the old check couldn't see), a test of an upgrade in place, messages compared in full, and three corrections to the README and these notes. 34 tests pass on Home Assistant 2026.10.4 with pytest-homeassistant-custom-component 0.13.375 on Python 3.14.4, with ion-lan 0.3.0 from ion-lan-python 088fde0 (#3's branch) and ion-lan-simulator 9245318, in 60 s, with no blocking-call reports. ruff 0.17.8 is clean, and the leftover scan has no hit to fix.

**Tested** against the simulator, on top of November's list below, now with ids: every relay entity's unique ID, entity ID and name, for a relay as it leaves the factory and for the groups 1, 1, 1, 2 (`test_ids.py`), and no numbered channel or group in any attribute; the switch's `channels`; the messages that name a group, word for word (`mode_refused` up to the relay's own reason); a regroup and back, with the id layouts in the coordinator and the log, and exactly the entities of the groups that are gone removed from the registry; channels moving between groups that stay; voltage events sent by channel id, and a channel number refused; an upgrade in place over 0.2's registry entries (`test_upgrade.py`); the strings in en.json: names from id placeholders, the product names, no "circuit".

**Not tested:** a running Home Assistant (only the test harness), HACS, a real relay or HANblue®, translations other than English, an upgrade in place in a running Home Assistant (only over registry entries made in the harness), and how the frontend shows names that start with a lowercase id.

### Open for Gonçalo

- **No migration from 0.2**, since it has no users. Anyone who has 0.2 installed gets new channel and group entities, keeps the 0.2 ones as no longer provided, and has to change automations. A migration of unique IDs and entity IDs (`async_migrate_entry`, config entry version 2) is possible if someone needs it.
- **The device name of a HANblue® has no ®**, so its entity IDs stay `sensor.hanblue_<device ID>_...` (above). The alternatives are entity IDs with `_r_` in them, or entity IDs set in code, which Home Assistant discourages.
- **Names that start with a lowercase id** ("group1 mode", "channel1 voltage", "Release group1"): the ids verbatim, as decided. Check that they read well in Home Assistant's lists and cards.
- **ion-lan isn't on PyPI**, in any version, so `requirements: ion-lan==0.3.0` can't install yet, and the README's TODO stays. Publishing needs ion-lan-python#2 and #3 merged first.
- **ion-lan-simulator is private**, so contributors outside the organisation can't run the tests that need a device.
- **November's point on deleted group entities can close**: on Home Assistant 2026.10, a group that comes back gets its old entities back, with their names, areas and icons, so nothing given to them is lost.
- The other questions from November, below, are still open.

## Moving to ion-lan 0.2.0: relay groups (November 2026)

Branch `marathon/pip-npm-drivers`, November 2026. The relay firmware replaced its two build variants (four single-phase channels, or three phases and the neutral) with relay groups: each of the four channels belongs to one of up to four groups, and the relay switches a group's channels together. Each group has a mode: `schedule`, `manual_override` or `managed` can be commanded; `schedule_override`, `timetable`, `local_control`, `fault` and `unknown` are only reported, and `fault` and `local_control` lock the group until it gets `manual_override`. ion-lan 0.2.0 follows the firmware, and this integration follows ion-lan.

### Plan

1. [x] Test environment: Python 3.14, `pytest-homeassistant-custom-component`, ion-lan from its branch.
2. [x] Entities per group (switch, mode select, reported-mode sensor, locked binary sensor, release button); per-channel sensors and totals stay; no variant or three-phase logic. 728072e.
3. [x] Reload the entry when the relay's groups change. 728072e.
4. [x] Tests against the ion-lan simulator. 5ef42cd.
5. [x] README (0fb48e8), these notes, banned-word scan, PR.

### What changed

**Entities.** Per channel, as before: nine sensors (three disabled at first) and a voltage-event entity. Per relay group that exists, with unique IDs `<serial>_group_<n>_<key>`:

| Key | Entity | Name |
|---|---|---|
| `relay` | switch | "Group 1: channels 1, 2, 3" ("Group 4: channel 4" for one channel), attribute `channels` |
| `mode` | select | "Group 1 mode": `schedule`, `manual_override`, `managed` |
| `reported_mode` | sensor (enum) | "Group 1 reported mode", attributes `cause` and `pending_mode` |
| `locked` | binary sensor (problem) | "Group 1 locked" |
| `release` | button | "Release group 1" |

The relay-wide entities stay: total power and energy, frequency, stale measurements, device events. Gone: the channel switches and mode selects, the three-phase entities (L1 to L3 names, neutral current and voltage, neutral voltage events), the variant as the device's model ID, and the `timetable_mode` errors. The device's software version is now `firmware_version` (deviceInfo's `fwVersion`, 2.3.0 in the simulator); the measuring chip's `controller_version` isn't shown. There are no users, so old unique IDs aren't migrated. The HANblue gets a power factor sensor per phase (`PhaseReading.power_factor`, new in 0.2.0). `manifest.json`: `ion-lan==0.2.0`, version 0.2.0.

**Entity IDs.** The switch's name holds its channels, which change when an installer regroups them, so `GroupSwitch.suggested_object_id` returns "Group N" and the entity ID is `switch.<device>_group_<n>` (the pattern core's `aosmith` uses). The other group entities take their IDs from their names.

**Regrouping.** `RelayCoordinator` keeps the layout of its first reading, `((group, channels), ...)`, and compares every later reading with it, both polled ones and those that commands return (`async_set_updated_data` is overridden). On a change it logs the new and old groups at info level and calls `async_schedule_reload` once. Setup removes the registry entries of the groups that are gone (`_async_remove_gone_groups` in `__init__.py`) before the platforms add the current ones. ion-lan reads its group map again at once when the set of groups changes, and otherwise every 60 s, so a channel that moves between two groups that both stay shows within a minute.

**Commands.** `GroupEntity._async_command` (in `entity.py`) sends a command and pushes the reading it returns to the coordinator, so every entity updates at once. ion-lan's errors become:

| ion-lan | Switch | Mode select | Release button |
|---|---|---|---|
| `RelayLockedError` (nothing sent) | `ServiceValidationError` `group_locked` | `ServiceValidationError` `group_locked_mode`, also for manual override (checked with a fresh read, since ion-lan takes it as the release) | (only the button releases) |
| `RelayModeError` | `ServiceValidationError` `group_not_manual`, or `group_mode_changing` while a mode change is under way (nothing sent) | `HomeAssistantError` `mode_refused`: the relay's 409 and its reason | as the select |
| `GroupError` | `HomeAssistantError` `group_gone`, after a refresh that starts the reload | same | same |
| `CommandTimeoutError` | `HomeAssistantError` `command_timeout`, after a refresh | `mode_timeout` | `mode_timeout` |
| other `IonLanError` | `command_failed` | same | same |
| `DeviceNotReadyError` (503 at startup) | in the coordinator: `UpdateFailed` `relay_starting`, so setup is retried | | |

The switch refreshes before choosing between `group_not_manual` and `group_mode_changing`, so the message and the entities show what ion-lan saw. The release button reads the groups first and refuses (`group_not_locked`, nothing sent) for a group that isn't locked. The select reads the groups first when asked for manual override and refuses a locked group (`group_locked_mode`, nothing sent): only the button releases a lock, as in the Node-RED, FUXA, OPC UA and ioBroker drivers, so that an automation that puts every group in manual override never clears a protection trip.

**Shown modes.** The select shows the mode a change is on its way to, else the reported one; `schedule_override` shows as `schedule` (an override on top of the schedule, until its next event); a lock, the internal timetable and unknown modes show as unknown. The reported-mode sensor is an enum of the seven known modes; `unknown` becomes the sensor's own unknown state, since an enum option named `unknown` would look like it. Labels: `managed` is "Demand management" (the firmware's web page says "Energy Management (DSM)"), `timetable` "Internal timetable", the causes `highve` and `lowve` "High PE voltage" and "Low PE voltage" (the firmware's web page: "High V(PE)", "Low V(PE)").

### How to test

```sh
git clone -b marathon/pip-npm-drivers https://github.com/ion-intelligent-electricity/ion-lan.git ../ion-lan-clone
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component -e ../ion-lan-clone/python
ION_LAN_SIMULATOR=../ion-lan-clone/simulator/ion_sim.py .venv/bin/python -m pytest -q -p no:cacheprovider \
  -o log_cli=true --log-cli-level=WARNING | grep -c "Detected blocking call"   # 0
.venv/bin/ruff check custom_components tests
```

Before a PR, also run the banned-word scan of the marathon spec (SPEC.md §1, in the prompts repository) over the tracked files and the commit messages.

The tests start the simulator themselves, one process per test, on free local ports. `test_channels_move_between_groups` patches `ion_lan.relay.GROUP_MAP_MAX_AGE` to 0 so that it needn't wait the minute; `test_a_relay_that_doesnt_switch` patches `custom_components.ion.const.COMMAND_TIMEOUT` to 1.5 s. `test_a_schedule_override` starts a schedule override with a request from "another app" straight to the simulator (`Simulator.send_as_another_app`), since ion-lan refuses switch commands for a group on its schedule; the integration itself only talks to the relay through ion-lan.

### Status

- 2026-11-29 23:50: branch created; the 21 tests of ion-lan 0.1.0 pass on Home Assistant 2026.10.4 (Python 3.14.4). ion-lan 0.2.0 isn't ready yet (its `docs/CHANGELOG.md` says "not started").
- 2026-11-30 04:15: ion-lan 0.2.0 is ready on its branch (ae3e533, installed editable from `/projects/sandbox/ref/ion-lan-home-assistant`). The integration moved to it: 728072e (entities, regrouping), 5ef42cd (tests), 0fb48e8 (README), 46e6782 (a message). 29 tests pass on Home Assistant 2026.10.4 with pytest-homeassistant-custom-component 0.13.375 on Python 3.14.4, in about a minute, with no blocking-call reports; ruff is clean; the banned-word scan has no hits.

**Tested** against the simulator: setup, the 503 of a relay that is starting, reauthentication and reconfigure; sensors, the stale sensor and unavailability; switching a one-channel and a three-channel group (one command per group); every refusal above, with its English message; demand management and its cause; a schedule override; fault and local-control locks and their release by the button, and the select's refusal of every mode for a locked group; switch and mode timeouts; the 409 for a second mode change; regrouping (fewer groups, back to four, channels moving between groups that stay, a command for a group that is gone); voltage and device events; the HANblue; every string in `en.json` used, and every one used present.

**Not tested:** a running Home Assistant (only the test harness), HACS, a real relay or HANblue, the firmware's #94 behaviour itself (the simulator follows the issue's text), a regroup noticed by the minute's re-read of the group map in real time (the test patches the minute away), translations other than English.

- 2026-11-30 13:45: resumed in a new session. The mode select now refuses manual override for a locked group too, so only the release button clears a lock, as in the other drivers (the review asked for the same rule everywhere). 29 tests pass again (HA 2026.10.4, pytest-homeassistant-custom-component 0.13.375, Python 3.14.9, ion-lan `ae3e533`); ruff is clean; the banned-word scan has no hits.

### Open for Gustavo

- **Firmware it needs:** the relay's main branch still has `channel_N` keys and POST on `/api/relays`, and releases a lock only with the mode `unlock`. The integration (through ion-lan 0.2.0) needs the firmware's group keys and PATCH (PRs #86 to #90) and `manual_override` as the release (issue #94); until then a release is refused with a 409.
- **The release button refuses a group that isn't locked.** The spec makes the release `set_mode(MANUAL_OVERRIDE, group)`; on an unlocked group that would quietly take the group off its schedule or demand management, so the button says the group isn't locked and sends nothing (it reads the groups first, in case someone released it meanwhile). Choosing Manual override in the select still works for any group that isn't locked. Say if the button should put any group in manual override.
- **Entities of a group that is gone are deleted** from the entity registry when the entry reloads, so a group that comes back gets fresh entities: a name, area or icon given to the old ones is lost. Keeping them as unavailable entities instead is a one-line change.
- **Switch commands for `managed` groups** are refused, as ion-lan and the app do, although the firmware takes them (as an override of demand management). Same question as in ion-lan's notes.
- **Schedule overrides**: Home Assistant can't start one, since ion-lan refuses switch commands for a group on its schedule (a client can't tell how the firmware was built); a feature list in `/api/deviceInfo` (in the UNPLANNED firmware issue) would allow it. During an override that another app started, the switch works and the select shows Schedule.
- **Labels** to confirm: "Demand management" for `managed`, "Internal timetable" for `timetable`, "High PE voltage" and "Low PE voltage" for the causes `highve` and `lowve`.
- **The measuring chip's firmware version** (`controller_version`) isn't shown: Home Assistant's device info has one software version, which now holds `firmware_version`. A diagnostic sensor or a diagnostics download could show it.
- From October and still open: ion-lan isn't on PyPI, so HACS can't install the integration (`requirements: ion-lan==0.2.0`; a TODO in the README); where installers get the CA file and client certificates (a TODO in the README); AGPL-3.0 or MIT (most custom integrations use MIT or Apache-2.0); a relay that starts asking for a client certificate needs Reconfigure, because ion-lan raises the same `AuthenticationError` for a refused passcode and a refused certificate.

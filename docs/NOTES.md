# Notes: moving to ion-lan 0.2.0 (relay groups)

Branch `marathon/pip-npm-drivers`, November 2026. The relay firmware replaced its two build variants (four single-phase channels, or three phases and the neutral) with relay groups: each of the four channels belongs to one of up to four groups, and the relay switches a group's channels together. Each group has a mode: `schedule`, `manual_override` or `managed` can be commanded; `schedule_override`, `timetable`, `local_control`, `fault` and `unknown` are only reported, and `fault` and `local_control` lock the group until it gets `manual_override`. ion-lan 0.2.0 follows the firmware, and this integration follows ion-lan.

## Plan

1. [x] Test environment: Python 3.14, `pytest-homeassistant-custom-component`, ion-lan from its branch.
2. [x] Entities per group (switch, mode select, reported-mode sensor, locked binary sensor, release button); per-channel sensors and totals stay; no variant or three-phase logic. 728072e.
3. [x] Reload the entry when the relay's groups change. 728072e.
4. [x] Tests against the ion-lan simulator. 5ef42cd.
5. [x] README (0fb48e8), these notes, banned-word scan, PR.

## What changed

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

## How to test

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

## Status

- 2026-11-29 23:50: branch created; the 21 tests of ion-lan 0.1.0 pass on Home Assistant 2026.10.4 (Python 3.14.4). ion-lan 0.2.0 isn't ready yet (its `docs/CHANGELOG.md` says "not started").
- 2026-11-30 04:15: ion-lan 0.2.0 is ready on its branch (ae3e533, installed editable from `/projects/sandbox/ref/ion-lan-home-assistant`). The integration moved to it: 728072e (entities, regrouping), 5ef42cd (tests), 0fb48e8 (README), 46e6782 (a message). 29 tests pass on Home Assistant 2026.10.4 with pytest-homeassistant-custom-component 0.13.375 on Python 3.14.4, in about a minute, with no blocking-call reports; ruff is clean; the banned-word scan has no hits.

**Tested** against the simulator: setup, the 503 of a relay that is starting, reauthentication and reconfigure; sensors, the stale sensor and unavailability; switching a one-channel and a three-channel group (one command per group); every refusal above, with its English message; demand management and its cause; a schedule override; fault and local-control locks and their release by the button, and the select's refusal of every mode for a locked group; switch and mode timeouts; the 409 for a second mode change; regrouping (fewer groups, back to four, channels moving between groups that stay, a command for a group that is gone); voltage and device events; the HANblue; every string in `en.json` used, and every one used present.

**Not tested:** a running Home Assistant (only the test harness), HACS, a real relay or HANblue, the firmware's #94 behaviour itself (the simulator follows the issue's text), a regroup noticed by the minute's re-read of the group map in real time (the test patches the minute away), translations other than English.

- 2026-11-30 13:45: resumed in a new session. The mode select now refuses manual override for a locked group too, so only the release button clears a lock, as in the other drivers (the review asked for the same rule everywhere). 29 tests pass again (HA 2026.10.4, pytest-homeassistant-custom-component 0.13.375, Python 3.14.9, ion-lan `ae3e533`); ruff is clean; the banned-word scan has no hits.

## Open for Gustavo

- **Firmware it needs:** the relay's main branch still has `channel_N` keys and POST on `/api/relays`, and releases a lock only with the mode `unlock`. The integration (through ion-lan 0.2.0) needs the firmware's group keys and PATCH (PRs #86 to #90) and `manual_override` as the release (issue #94); until then a release is refused with a 409.
- **The release button refuses a group that isn't locked.** The spec makes the release `set_mode(MANUAL_OVERRIDE, group)`; on an unlocked group that would quietly take the group off its schedule or demand management, so the button says the group isn't locked and sends nothing (it reads the groups first, in case someone released it meanwhile). Choosing Manual override in the select still works for any group that isn't locked. Say if the button should put any group in manual override.
- **Entities of a group that is gone are deleted** from the entity registry when the entry reloads, so a group that comes back gets fresh entities: a name, area or icon given to the old ones is lost. Keeping them as unavailable entities instead is a one-line change.
- **Switch commands for `managed` groups** are refused, as ion-lan and the app do, although the firmware takes them (as an override of demand management). Same question as in ion-lan's notes.
- **Schedule overrides**: Home Assistant can't start one, since ion-lan refuses switch commands for a group on its schedule (a client can't tell how the firmware was built); a feature list in `/api/deviceInfo` (in the UNPLANNED firmware issue) would allow it. During an override that another app started, the switch works and the select shows Schedule.
- **Labels** to confirm: "Demand management" for `managed`, "Internal timetable" for `timetable`, "High PE voltage" and "Low PE voltage" for the causes `highve` and `lowve`.
- **The measuring chip's firmware version** (`controller_version`) isn't shown: Home Assistant's device info has one software version, which now holds `firmware_version`. A diagnostic sensor or a diagnostics download could show it.
- From October and still open: ion-lan isn't on PyPI, so HACS can't install the integration (`requirements: ion-lan==0.2.0`; a TODO in the README); where installers get the CA file and client certificates (a TODO in the README); AGPL-3.0 or MIT (most custom integrations use MIT or Apache-2.0); a relay that starts asking for a client certificate needs Reconfigure, because ion-lan raises the same `AuthenticationError` for a refused passcode and a refused certificate.

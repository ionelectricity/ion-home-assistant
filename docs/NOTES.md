# Notes: moving to ion-lan 0.2.0 (relay groups)

Branch `marathon/pip-npm-drivers`, November 2026. The relay firmware replaced its two build variants (four single-phase channels, or three phases and the neutral) with relay groups: each of the four channels belongs to one of up to four groups, and the relay switches a group's channels together. Each group has a mode: `schedule`, `manual_override` or `managed` can be commanded; `schedule_override`, `timetable`, `local_control`, `fault` and `unknown` are only reported, and `fault` and `local_control` lock the group until it gets `manual_override`. ion-lan 0.2.0 follows the firmware, and this integration follows ion-lan.

## Plan

1. [ ] Test environment: Python 3.14, `pytest-homeassistant-custom-component`, ion-lan from its branch.
2. [ ] Entities per group (switch, mode select, reported-mode sensor, locked binary sensor, release button); per-channel sensors and totals stay; no variant or three-phase logic.
3. [ ] Reload the entry when the relay's groups change.
4. [ ] Tests against the ion-lan simulator.
5. [ ] README, these notes, banned-word scan, PR.

## Status

- 2026-11-29 23:50: branch created; the 21 tests of ion-lan 0.1.0 pass on Home Assistant 2026.10.4 (Python 3.14.4). ion-lan 0.2.0 isn't ready yet (its `docs/CHANGELOG.md` says "not started").

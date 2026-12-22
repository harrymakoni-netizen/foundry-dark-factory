# FOUNDRY

**Team:** HJM (Harry Makoni, solo). **Project:** FOUNDRY
**Track:** Exposure, Dark Factory Hackathon (Starfield Labs x BAND), December 2026
**Submitted:** Stage 1

FOUNDRY is a three-seat software factory in Band Desktop. Conductor plans and coordinates, Developer builds, and Examiner checks the exact committed revision independently. The code in `stage-1/` was written and committed by the Developer seat.

| Path | What it contains |
| --- | --- |
| [`FACTORY.md`](FACTORY.md) | How to stand the factory up, design choices, measured time and cost, failures and limits |
| [`ROSTER.md`](ROSTER.md) | Seat identities, runtime settings and ownership |
| [`mandates/`](mandates/) | Working instructions for each seat |
| `room.json` | Full, unedited download of the room that built Stage 1 |
| `usage.json` | Tokens used by the three seats |
| [`stage-1/`](stage-1/) | The Stage 1 service. Start with [`RUN.md`](stage-1/RUN.md) |

## Result

Commit `a0ef4efa31b082c3dc54cbd1a7d6a00a2ddad896`:

- 8 of 8 shipped Stage 1 checks passed in host mode, and the harness claimed Stage 1.
- 9 of 9 independent HTTP checks written by Examiner passed, plus a forced-restart check on its second run.
- The isolated harness run did not complete. Its runner image build timed out before any test started.

## What to know about this run

This was not an unattended run. The room was opened as a development rehearsal, the seats asked for command approvals throughout, and the owner sent four messages after the first dispatch. `room.json` shows all of it, and [`FACTORY.md`](FACTORY.md#human-input) lists it.

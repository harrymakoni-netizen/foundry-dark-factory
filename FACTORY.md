# FOUNDRY factory

This is the operating guide for reproducing the three-seat setup. [ROSTER.md](ROSTER.md) identifies the rehearsal seats and [mandates/](mandates/) defines how they work. Task requirements come in through the room when each stage starts. The mandates can be used for a different project without changing their delivery or review rules.

## Prepare a run

1. In Band Desktop, create a fresh room with three distinct coding-agent seats named Conductor, Developer, and Examiner. Configure the corresponding mandates and record each seat’s actual harness, model, and effort when known. Include any standing instructions or skills the seats will use, and begin with saved or shared work memory empty.
2. Prepare a fresh result repository separate from the source material and a separate location for check output. Give seats the exact absolute paths and confirm each can reach the checkout it is expected to work in. Set distinct Git identities and confirm room mentions, local commits, builds, and independent checks can run before dispatch. Keep credentials out of the repository and room. During a rehearsal, resolve environment issues before using this setup for a judged run.
3. Dispatch the deliverable, complete current specification or its path, available inputs, and local constraints once per stage. During a judged run the dispatch is the only human input for that stage. Resolve choices inside the band and record a blocker with available evidence if the work cannot proceed. Open later specifications only after the preceding stage is final. For a later stage, extend a copy of the previous stage and keep the earlier deliverable intact.

## Deliver and review

1. Conductor reads the current specification, records acceptance criteria, and assigns work with the complete task and specification in addressed room handoffs. Conductor identifies the highest-risk behavior and the earliest check that can test it. One seat owns each change and each evidence-producing action.
2. Developer implements from the specification in the designated repository area. In parallel, Examiner derives independent checks from the same requirements. This gives Examiner a way to catch omissions even when the implementer’s smoke checks pass.
3. Developer posts the full commit SHA, build and run commands, smoke checks and their results, and any blockers. Examiner independently reviews that SHA from a clean checkout, follows the shipped run instructions, and checks the acceptance criteria and likely failure cases. Run heavyweight checks one at a time when sharing a host.
4. Examiner attaches or references preserved results with the tested SHA, command and environment, observed result, and any checks that could not run. On rejection, give Developer a reproducible case with expected and observed behavior. Developer commits the fix and hands off the new SHA for recheck. Conductor closes only after the required evidence matches the accepted SHA, or reports an incomplete outcome with the outstanding checks and blockers.

## Preserve evidence

- Use fresh output paths for each run, including failed attempts. Keep the original Git history and substantive, addressed room exchanges. When a command fails, preserve the useful error and record which checks that failure prevented.
- After the run, download the full room session after work ends. Review it for sensitive information before using the official export as `room.json`, or the guide’s per-stage equivalent. Generate `usage.json` from the final run’s real supported session logs and record seat coverage and exclusions. Record elapsed time and cost only from measured evidence, with any unavailable measurement called out. Capture the actual work and handoff in the submission recording.

## Design choices

| Choice | Why | What it costs |
| --- | --- | --- |
| Three seats with separate ownership | The seat that writes the code never gives the verdict on it | Handoffs take time, and one stalled seat holds up the others |
| Examiner writes checks before seeing the code | Checks come from the specification, so they can catch what the implementer missed | Two seats read the whole specification |
| Everything is tied to a full commit ID | Build, review and verdict refer to the same code | Any fix needs a new handoff and a recheck |
| Full specification pasted into the handoff | No seat depends on finding an earlier message | Long messages, here split into five parts |
| Same model on all seats | One sign-in and one setup to maintain | Seats may share blind spots, and one usage limit stops everyone |

## The submitted run

Times are UTC on 21 December 2026, taken from `room.json`.

| Time | Event |
| --- | --- |
| 16:28 | Task dispatched |
| 16:38 | Conductor published the plan |
| 16:40 | Conductor sent the full specification in five parts |
| 16:43 | Examiner's independent checks were ready |
| 16:48 | Developer committed Stage 1 and handed over the commit ID |
| 17:27 | Examiner reported the independent and host-mode results |
| 17:33 | Examiner stopped when the workspace ran out of credits |

Dispatch to commit took 20 minutes. Dispatch to verified result took 59 minutes, about half of it spent on the isolated run that timed out.

### Cost

| Seat | Effort | Input | Cached input | Output |
| --- | --- | ---: | ---: | ---: |
| Conductor | high | 137,763 | 11,825,758 | 18,661 |
| Developer | medium | 179,270 | 12,845,554 | 22,710 |
| Examiner | high | 206,780 | 27,436,653 | 59,608 |
| **Total** | | **523,813** | **52,107,965** | **100,979** |

All seats ran `gpt-6.2-sol` in Codex. At the price table in the event harness this is about $7.27. The seats ran on a subscription, so this is an equivalent, not a bill.

### Human input

- The owner restarted Developer after its first runtime failed to sign in, and told it to pick up the task.
- The owner asked Conductor to prepare the factory documents.
- The owner sent Examiner two messages about the test environment, the second asking for the isolated run.
- The three seats posted 80 command-approval requests between them.
- The mandate files were drafted during this run and the Examiner's settings were added to its file afterwards. The seats did not start with these exact files.

### What went wrong and how it was handled

- **Edge case raised before the commit.** Conductor pointed out that an upgrade closing only a zero-severity item still counts. Examiner added a check for it, and Developer confirmed the committed planner handled it.
- **False failure in a check.** The first forced-restart check failed because it polled an old port. Examiner traced the fault to its own check, fixed it and reran it. The failed log was kept.
- **Isolated run not completed.** The browser download was too slow for the 30-minute build limit. Examiner reported it as an infrastructure failure and did not count it as a pass.
- **Credits ran out.** This ended the run before the isolated check could be repeated.

Examiner did not reject any commit in this run.

### A later attempt

On 22 December the owner tried running separate practice seats inside Docker Sandbox to remove the approvals. The seats could not commit through the tool their setup required, so that attempt produced no stage and none of it is submitted.

## Before the next run

1. Set and test unattended permissions before dispatch.
2. Build the isolated runner image in advance.
3. Check that there is enough model usage for the whole run.
4. Load these mandates into the seats before the room opens.

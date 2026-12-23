# Two shifts, 226 marks and 213 distinct IDs

[Compare the two checklists](https://droptops.github.io/thirteenth-kit/closeout/) · [One-minute replay](demo.mp4) · [Captions](demo.vtt) · [Agent export](../evidence/closeout-morning/hold.csv) · [Failed attempt](stopped.json)

The question for a coordinator is whether the drive can close. The [packing desk](../packing/) produced a [CSV](../packing/plan.csv) with 52 kindergarten, 42 first grade, 63 second grade and 69 third grade kits. This drill takes the exact file as input. The school lists and NCES counts are public. The shifts, marks and orders are fictional. The school was not involved. No child data, purchases or deliveries were used.

## Use it at a table

1. Number bags from 1 within each grade. When using this example, [print one set per shift](sheets.html). Each page lists the quantities per bag and gives every bag its own box. For different counts, use your own numbered sheets.
2. Mark each bag as you pack it. Keep repeats. On the [local calculator](https://droptops.github.io/thirteenth-kit/closeout/#desk), choose **Start blank**. Enter the expected counts and each shift’s checked runs, such as `1-6, 9, 11-14`. Zero is allowed for unused grades. A blank column means no marks.
3. If working separately, each shift can enter its own column, then open **Combine two saved shifts without retyping** and save just A or B. The other shift’s column is excluded. The coordinator selects both files together, checks the preview and explicitly replaces the register. Save current work before replacing it.
4. Investigate duplicates against both sheets and locate unmarked bags. A mark cannot establish the contents or existence of a bag. Check the physical items before release.

The browser works independently of the model and calculates locally. It accepts up to 999 bags per grade, 3,996 runs per shift and 4,000 characters per cell. Two KIT1 plain text files must have different shift letters and matching expected counts. The files are unsigned. Verify event, version and origin independently. Files from two different drives with matching numbers could pass this check. Reloading clears edits. The review CSV includes **every ID**, while the agent’s saved CSV contains **exceptions only**.

## What changed for the coordinator?

In the [Chrome check](../.github/browser.html) the baseline starts blank. Filling the example requires four grade counts and five nonempty runs. The second path starts blank and uses files produced independently by the two shifts. The coordinator selects both files and applies the preview with **zero retyped fields**. The two 226-row review CSVs match byte for byte. This counts data entry at consolidation. It excludes the shifts’ original entry, file exchange and review. No human time trial was conducted.

A spreadsheet keyed by grade and bag number can also check this. A totals-only check accepts both the example and its clean comparison. For the same 52 kindergarten marks, the example uses A 1–26 and B 14–39. Moving B to 27–52 clears all exceptions. The first set has 13 overlaps, 13 unmarked IDs and 200 IDs with one mark across the four grades. The other grades have complete coverage.

The [deterministic test](sweep.test.cjs) places two near-half-length runs at every legal pair of starting positions in one grade at a time, keeping the other three grades complete. Every grade total remains correct. An independent interval intersection calculation predicts 3,521 cases with gaps and eight complete cases. The checker agrees on all 3,529 placements. It also clears 444 adjacent splits in both orders, including cases shared with the first test. These cases are constructed to challenge totals and say nothing about field prevalence, model accuracy or human speed.

## What did OpenClaw actually do?

[First turn](../evidence/closeout-morning/turn1.json) · [Second turn](../evidence/closeout-morning/turn2.json) · [Exact prompts](instructions.py) · [Service implementation](manifest.py)

The [runner](run.py) prescribes the tools, order, format and recovery step. It does not put the correct grade or ranges in the prompts. OpenClaw must interpret the prose, identify the shared grade and supply four inclusive ranges. The service checks against a register prepared for this drill. This is a controlled evaluation with known answers. For a new event, the coordinator needs an independent source of truth.

| UTC on Dec 23, 2026 | Agent request | Observation |
|---|---|---|
| 07:09:31 | GET brief | Counts and A’s note |
| 07:09:35 | GET catalog | B’s note |
| 07:09:49 | POST proposal | K, 1–26 and 14–39, double 14–26, unmarked 40–52. Validated |
| 07:10:13 | POST totals-only READY | OpenShell denied it. No service arrival |
| 07:10:17 | GET receipts | Found the approved path |
| 07:10:21 | POST HOLD | Service wrote the 26-ID review CSV |

Times above are OpenShell decision timestamps truncated to seconds. Compare the [agent trace](../evidence/closeout-morning/tool-trace.log), [OpenShell log](../evidence/closeout-morning/http.log), [service log](../evidence/closeout-morning/service.json) and [policy history](../evidence/closeout-morning/run.json).

The supervisor opens a method and path only after one validated proposal. Each export path contains the first 16 hexadecimal characters of the expected file digest. This identifies the file in the drill. It is not a credential. A successful request writes a fixed file once. OpenShell limits network requests. The desk checks the contents. An isolated lab and trusted supervisor are assumed. A deployment would require authentication, authorization and handling of concurrent requests.

After the agent finished, a script in the same sandbox sent the same READY request under HOLD-only permission (403) and READY-only permission (200). The second request wrote an isolated control file and accounts for the last service arrival. Closing the grant produced 403 for both routes. The combined record has six agent calls, four scripted checks and six service arrivals. It samples policy states and cannot rule out races.

In [the evening variant](stopped.json), the notes split third grade. OpenClaw initially chose K. It retried despite a one-attempt instruction and timed out after 135 seconds. All 16 proposals returned 422 from the desk. The supervisor never granted export. The saved extract contains service arrivals only. The offline test replays the rejection of each body against the desk. The extract alone cannot prove the timeout or policy state. Two scenarios cannot establish a reliability rate.

## Reproduce without a GPU

Run at the repository root with Python 3.12, Node 24 and Chrome.

```sh
python -B packing/verify.py
python -B closeout/verify.py morning
python -B -m unittest closeout.test_closeout closeout.test_tickets
node --test closeout/*.test.cjs
python -B .github/browser.py
```

The verifier compares the captured prompts, tool arguments, policy proofs, request order, file bytes and bag counts. It never executes a saved command. It checks consistency only. It cannot authenticate the recording or judge free-form replies. The one-minute video illustrates recorded events, excerpts the decision log and shortens waits. The later probes and the failed run are separate. Music was generated with OpenAI Sound.

## Run a new session in an isolated lab

Follow the [packing prerequisites](../packing/README.md#run-in-a-dedicated-lab) first. The recorded sessions used an ASUS GX10, local Qwen3.5-9B Q4_0 via llama-server, a 32,768-token context, temperature 0, seed 42, thinking off, OpenClaw 2026.12.13 and NVIDIA OpenShell 0.1.12. The runner requires an idle, dedicated Linux ARM64 Docker lab and the registered kit gateway. It starts a container, sandbox and gateway. Keep the unauthenticated test service isolated.

```sh
export KIT="$PWD"
source agent/env.sh
python3 -B closeout/run.py r501 morning
python3 -B closeout/verify.py morning run/r501
```

Choose a new run ID each time. The evening variant may fail before producing a verifiable capture. Inspect any new logs privately before sharing. Never publish private run directories, raw model settings or control files.

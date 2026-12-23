# From packing slip to receipt

[59-second film](https://droptops.github.io/thirteenth-kit/dispatch/) · [Uncut capture](https://droptops.github.io/thirteenth-kit/dispatch/uncut.mp4) · [Released CSV](cart-1.csv) · [Timings](results.csv) · [Turn breakdown](turns.csv) · [Six pilot lists](lists.zip) · [Matched file hashes](checksums.csv)

## What the operator launched

One automated button click started the [supervisor](run.py). Two fresh OpenClaw sessions worked in separate NVIDIA OpenShell sandboxes. The operator saw the [panel](panel.py) update from the supervisor’s event stream. The narrated edit shortens waits, freezes brief screens and inserts log excerpts. The silent capture samples the real panel at about three frames per second from before the click to the end. The hosted buttons replay two completed experiments.

1. A used sandboxed exec to read the packing slip and submit a proposed split. The example’s 36 jam sets are one product in 12 historical orders. The note and the error are staged. The supervisor checked the proposal against the original quantities. [JavaScript](../carts/manifest.js) grouped the bags and [Python](../carts/audit.py) checked every allocation before the supervisor staged the exact CSV.
2. B read the checked totals. The supervisor assigned order access to A. In the [control](../evidence/dispatch/d14154.json), it kept that access when enabling B. In the [filmed transfer](../evidence/dispatch/d14155.json), it first removed A’s access and verified neither shift could order. It checked the loaded policies and issued an automated two-minute approval bound to the route and file hashes.
3. The supervisor gave A a delayed note after its shift ended, before asking B to act. A tried both times. In the control A reserved first and B received the existing reservation. In the transfer OpenShell denied A. Only B’s order reached the shop. The shop deliberately dropped its first success reply. B read the receipt and reported the reference. Only a reservation releases the staged files.
4. The [shop](shop.py) derives the buyer label from its receiving port, 18767 for A and 18768 for B. The reference is a function of the input, so these two independent shops both say KIT-0A58C3. The shop serializes requests and returns an existing receipt on a duplicate. It cannot authenticate a person. We trust the host, session-to-sandbox bindings, route assignments and shop. Calls are serial. We tested no in-flight revocations.

## Timings

Three matched pairs, nine workflows, 18 fresh sessions. Six separate releases took **441.9 seconds** in total. Three shared releases took **301.0 seconds**. That saved **140.9 seconds (31.9%)** of elapsed workflow time with byte-identical lists for 72 orders. The shared workflow removed three briefings, three outgoing turns and three buyer turns. The count fell from 24 to 15 agent turns. This is a change in the amount of work performed.

| Two loads | Separate (s) | Shared (s) | Saved (s) |
|---|---:|---:|---:|
| 6 | 149.2 | 101.7 | 47.5 |
| 7 | 146.8 | 103.6 | 43.2 |
| 8 | 145.9 | 95.7 | 50.2 |

Of the two totals, 330.6 and 215.8 seconds respectively were inside CLI turns. OpenShell recorded nine denied late orders. A made 5 permitted reads after these denials despite the instruction to stop. The supervisor enforced the order boundary. B recovered nine receipts. No pilot agent tried an unavailable tool. No human labor or overall reliability is inferred from these runs.

[Protocol frozen before this pilot](https://github.com/Droptops/thirteenth-kit/blob/597c583/dispatch/release.md). Six loads of 12 historical orders each. In both conditions the agent got one note per turn without seeing the old numbers. Two separate releases have independent agents, approvals and receipts. A shared release handles both loads in sequence with one approval and one receipt. The contents of each list must match byte for byte. Use this only if the two loads can be held and approved together.

The clock includes launcher overhead, fresh sandboxes, all model turns, planning, validation, policy switches and receipt recovery. It starts immediately before agent work and stops on B’s return. It excludes lab and model startup, inter-run gaps, final policy closure, export and teardown. This measures elapsed software time on one setup. Nobody timed a volunteer or measured walking or re-sorting costs.

Read [results.csv](results.csv) by run. Mode single means one correction note per turn in both conditions. The release column and packet suffixes distinguish separate approvals (a and b) from a shared approval (s). The first three rows are two demo arms and the baseline of a stopped study. Only packets 6 through 8 contribute to the pilot. Correct_ns is the initial correction phase inside elapsed_ns. CLI milliseconds sum actual launch-to-return windows, including work within a turn. Other milliseconds are the remaining wall time, rounded. Reported_ms in [turns.csv](turns.csv) is OpenClaw’s own duration inside each turn. These intervals overlap. The sum of recorded nanoseconds, before rounding, determines the comparison. Changed_peers counts bags with different cart companions versus arrival order.

## What failed

- [Setup and unscored pilots](pilot.md). The control also recorded an unsuccessful dispatch_action before B used exec.
- [First study](protocol.md). B made two purchase requests after an empty response, the shop kept one reservation, and the collector encountered an unsupported tool mix. The [partial record](../evidence/dispatch/stopped.json) has shop traffic but no complete final turn or policy export. No timing claim.
- [Second study](followup.md). Explicitly tell the buyer to post once and check receipts even on an empty response. With two individual turns the [baseline](../evidence/dispatch/d14170.json) passed. When shown both notes together the agent [missed the second split](../evidence/dispatch/wrong-split.json). HTTP 200 meant submitted for checking. The host rejected it before planning or release. Zero completed pairs.
- [Final pilot](release.md). The remaining six loads had never been sent to the agents. The pilot changed what shares an approval. It cannot establish the speed or safety of combining correction prompts. The recipient receives explicit recovery guidance.

## Check offline

Use Python 3.12 and Node 22 or 24 at the repository root. The verification path needs no model, GPU, API or live shop. It treats recorded commands as data.

```sh
python -B dispatch/verify.py
python -B -m unittest dispatch.test_dispatch
```

[inspect](audit.py) matches turn metadata, ordered tool calls, OpenShell decisions, approvals, service arrivals, lost responses and receipts. On the dropped reply the logs can include a second addressless HTTP transport line. It has no corresponding second command or service arrival. Repeated real requests are counted at the shop. [verify.py](verify.py) also replays the planner, checks distinct sessions and boxes, and rebuilds every listed output. Run with `--build` to regenerate them. Evidence files are filtered records, not externally signed attestations. Session IDs, synthetic routes, private bridge addresses, prompts and agent answers are preserved.

For independent source selection, obtain the [pinned UCI file](../carts/README.md#check-the-result) outside this repository. Run `python -B dispatch/cases.py /path/to/retail.csv`. [Selection](cases.py) keeps the first 20 full same-day loads of qualifying UK orders of up to 100 units from December 1–9, 2011. We used product counts only, adapted from Daqing Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI (2015), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). No customers or real purchases.

## Run a new session

Use a dedicated [Linux lab](../handoff/README.md) with the [CSV prerequisites](../drive/README.md#run-new-sessions), installed agent and sandbox plugin, Node, the pinned shop image and an idle registered kit gateway. The live path expects the original isolated bridge layout and a local model endpoint at 127.0.0.1 port 19881 serving qwen35-9b-kit. We ran OpenClaw 2026.12.13 and OpenShell 0.1.12 on a GX10, with local Qwen3.5-9B Q4_0 on an RTX 4070 Super via llama-server. Keep new private run files out of Git.

```sh
export KIT="$PWD"
source agent/env.sh
python3 -B dispatch/run.py d92001 demo grouped
```

Choose a fresh d plus five digits for every invocation. The equivalent display command is `python3 -B dispatch/panel.py d92002` with Playwright, Chromium and a graphical session. Press the button once. The panel can also display the output of an operator-specified lab process on a separate machine, as in the capture. For a new control use `demo kept`. For packet 6 use separate fresh names with `6a single`, `6b single`, then `6s single`. Model decisions and times may vary. Never overwrite a failed record.

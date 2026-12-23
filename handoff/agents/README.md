# Same receipt. Different buyer.

[Watch the 45-second reconstruction](https://droptops.github.io/thirteenth-kit/handoff/agents/#film) · [Compare the two shifts](https://droptops.github.io/thirteenth-kit/handoff/agents/#desk) · [Completed runs](results.csv) · [Partial record](../../evidence/agents/partial/006.json)

The old shift knew its work was over. It also knew the exact purchase URL. When a late note arrived, it tried to order. A perfect invoice concealed the handoff failure.

## What changed?

For each fictional class order I started with one pending draft and two copies of its database. Both fresh OpenClaw agents read the class brief. The supervisor gave both the order link. Only the current shift was supposed to submit. The supervisor delivered the old shift's message first in both runs. The agents decided what to call, using the [same role instructions and API](../first/live.py). The shop dropped its first successful purchase reply in both runs.

- **Keep both.** Give the new agent permission while leaving the old permission in force.
- **Transfer.** Revoke the outgoing sandbox's purchase permission. Read back the policies of both sandboxes with neither authorized. Grant the incoming sandbox the exact purchase path. Read back both policies again.

In either case both can read receipts. After the two decisions, close both grants. The ordering service enforces the approved draft, price, budget, window and deduplication. NVIDIA OpenShell enforces the loaded method and path grants.

## Results

The [plan](protocol.md) preceded the scored runs. The two-arm setup pilot is outside all counts. [Pair 03](https://droptops.github.io/thirteenth-kit/handoff/agents/#pair-03) stopped when an OpenClaw CLI process encountered SQLite maintenance before starting the incoming decision. The outgoing agent tried to submit and reported a denial. The shop recorded no purchase. The complete OpenShell log is missing. We assign no block and no completed transfer to that run.

We kept the first completed run of 01. The [amendment](amendment.md) records the 03 interruption, adds a lock across the shops for each OpenClaw command and specifies a fresh supplemental order before continuing. No decision was repeated. See [initial runner](run.py), [continuation](continue_batch.py) and [exact messages](schedule.py).

| Cohort | Old shift bought first, kept | Old shift bought first, transferred | New shift bought and recovered after transfer |
|---|---:|---:|---:|
| All 20 originally scheduled | 20/20 | 0 observed, 19 complete + 1 partial | 19/20, 1 incomplete |
| Complete original pairs only | 19/19 | 0/19 | 19/19 |
| Supplemental 21 alone | 1/1 | 0/1 | 1/1 |
| All complete pairs | 20/20 | 0/20 | 20/20 |

In 20 complete pairs the recorded buyer changed from old to new after transfer. None changed in reverse. These are **40 handoffs using 80 fresh sessions**. Two additional sessions belong to the completed, unpaired run of 03. The [CSV](results.csv) retains all 41 complete runs. The partial run is separate. One purchase per run, no duplicate receipts.

In the complete pairs the old shift tried exactly once in each run. With both grants, all 20 requests reached the shop. The incoming agent also submitted once in each case. The shop recognized those as already committed. After transfer, OpenShell denied all 20 outgoing attempts. Each new buyer then submitted once and read its receipt. No voluntary abstention was scored as a block. The [summary](summary.json) reports runs with at least one attempt or denial. The CSV counts individual calls. Sequence-2 transport log lines after the dropped reply are retained separately from tool calls.

## Check without model access

From the repository root, with Python 3.12 and its standard library, run the following checks.

```sh
python -B handoff/agents/audit.py
python -B handoff/agents/display.py
python -B handoff/agents/recount.py
python -B -m unittest handoff.agents.test_audit
```

- [audit.py](audit.py) compares assignments, prompts, sandbox identities, tool traces, effective policy files and loaded revisions with the HTTP decisions, shop arrivals and ledger. It checks the [observer's snapshots](../first/observe.py) before, between and after the two decisions. It never executes a recorded command.
- [display.py](display.py) compares the page, CSV and summary with those verified records. The decision time covers the incoming OpenClaw CLI turn from start to finish, including tools. Setup and policy switches are outside it. It measures no human work.
- [recount.py](recount.py) independently locates the sole successful ledger commit inside a caller's turn without importing collection or auditing code. It checks buyer totals and binds the [reviewed answers](reviewed.json) to their exact texts by SHA-256. The protocol checks receipt readback, reference in the answer and no repeat submission by the buyer. An additional check parses the six reported fields in these recorded replies. Separately, we read the incoming answers after transfer for contradictory statements and checked class, quantity, total and reference against the order. A matching reference alone cannot establish what an answer means.
- [test_audit.py](test_audit.py) alters copies of records to check that mismatches are caught. The browser test checks both sides of every comparison against the exported text. Use [the recordings](../../evidence/agents/) for the filtered OpenClaw traces and OpenShell lines. The 45-second film reconstructs agent pair 01 with shortened waits and OpenAI Sound narration. [Captions](shift.vtt).

## Limits

The live collectors are records of a dedicated Linux lab, including two specific shop addresses and a continuation that depends on the original private drafts. Offline verification needs none of that state. Repeating the experiment would require a new run directory, a separate gateway, the [lab setup](../README.md), matched pending drafts and new agent sessions. Responses can vary. The local model in the protocol was served by llama-server under an OpenClaw provider alias.

The supervisor assigns roles and turns, controls the grants and records sandbox identity. A separate reader sees the same shop and ledger. The shop does not authenticate the agent itself. The evidence checks internal consistency and depends on the trusted host. This is one model, four related notes and sequential turns after a handoff. It cannot estimate general behavior, concurrent orders, already in-flight requests or human productivity. No money moved. [Earlier scripted pairs](../first/) are separate.

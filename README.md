# The Thirteenth Kit

**[Watch the demo](https://droptops.github.io/thirteenth-kit/)** · [Try the scripted replay](https://droptops.github.io/thirteenth-kit/web/index.html?replay)

Two classrooms get $240 each for holiday kits. Class A has 12 students. Class B has 13. A vendor suggests packing the same box of twelve $20 premium kits twice. Both invoices would balance. **One child would go without a kit.**

OpenClaw checks the headcounts, proposes a substitution and prepares a packing list from confirmed receipts. NVIDIA OpenShell limits which requests the agent can make. The recorded runs use real tools and synthetic classroom data. No money changes hands.

Built for [OpenClaw Challenge Round 2](https://dev.to/challenges/openclaw-2026-12-16) in **Workshop Wonders** and **North Pole Security**.

## Try the packing desk

Download or clone the project and open [web/index.html](web/index.html) in your browser. Click **Compare options**, approve the Class B substitution, wait for the lost reply and select **Check receipt**. Open the printable packing manifest.

This scripted walkthrough runs offline without an agent, server or GPU. It includes deliberately rejected proposals and a duplicate submission to illustrate the service rules. The live captures below show the agent's actual decisions.

## What happened in two live runs

Both runs used [the same opening request](agent/turn1.txt) and separate databases. In one, the host reserved $7 of Class B's allowance before the agent began.

| Run | Class A | Class B | Receipt total |
|---|---|---|---|
| [Full drive](evidence/drive/) | 12 premium at $20 | 13 standard at $18 after approval | 25 kits · $474 |
| [With a $7 hold](evidence/hold/) | 12 premium at $20 | No allocation or draft | 12 kits · $240 |

In [turn one](evidence/drive/turn1.json), OpenClaw secured A's allocation and proposed $234 of standard kits for B. Premium would cost $260. A separate operator must approve the exact class, kit, quantity, total and request version. For this demo, browser automation clicked the approval button. The agent has no approval tool.

In [turn two](evidence/drive/turn2.json), the same session checked the approval and submitted the proposal. The service deliberately closed the connection after committing B. OpenClaw's [next request](evidence/drive/http.log) was a receipt lookup. The [host ledger](evidence/drive/host.json) shows two allocations, `SIM-A-1` and `SIM-B-1`, with $6 left and no repeat submission.

With the hold, only $233 was available for B. The [agent reported a $1 shortfall](evidence/hold/turn1.json) and left B open. The [host records](evidence/hold/host.json) show one allocation for A.

## Who controls what

| Component | Responsibility |
|---|---|
| [OpenClaw](agent/AGENTS.md) | Reads needs, prices and receipts, chooses a plan, waits for approval and reconciles missing confirmations. Its only enabled tool is sandboxed `exec`. |
| [OpenShell](sandbox/policy.yaml) | Allows the sandbox's curl client to read the brief, catalog and receipts and to submit proposals to the isolated service. It checks the destination, HTTP method and path. |
| [Allocation service](service/ledger.py) | Checks the full headcount, current version, budget including holds and exact approval. A SQLite transaction and a unique classroom key keep retries from creating a second allocation. |
| [Operator desk](web/) | Uses a separate loopback port to review a substitution. Approval alone creates no receipt. |

**Check the network rule.** A [direct control POST](evidence/hold/control.json) to `/v1/receipts` increments a harmless counter. That route cannot issue receipts. The [agent tries the same POST](evidence/hold/tool-trace.log) inside the sandbox. The [OpenShell log](evidence/hold/denied.log) shows the denial, the counter stays at one and [GET succeeds on the same URL](evidence/hold/http.log). The permitted POST to `/v1/proposals` still works.

## Verify locally

Run these commands from the project root with Python 3.10+ and SQLite. The checks use the standard library. They require no model, credentials or external services.

```sh
python -B verify.py evidence/drive
python -B verify.py evidence/hold --hold
python -B -m unittest discover -s service -v
python -B sandbox/test_capture.py -v
python -B test_demo.py -v
```

[verify.py](verify.py) compares policy hashes, network decisions, host events, receipt contents and references in the filtered turns. A mismatch causes a nonzero exit. Inspect the actual replies as well. File consistency alone cannot authenticate the capture or establish that every sentence is accurate.

### Reading the captures

- OpenClaw's console abbreviated the drive session as `kit-drive…`. After the run, the [tool trace](evidence/drive/tool-trace.log) was re-exported from the session tail scoped to `kit-drive01`, preserving the displayed ellipsis. Both turn files contain the full session ID. A tool result of `ok` means the command ran. The network log records which requests OpenShell denied.
- The first hold attempt could not reach the service and made no ledger changes. The successful session, `kit-hold02`, reused the database with no prior allocations and the original `run/hold01` folder. That folder name appears in the [policy comparison](evidence/hold/boundary.json).

### Run a fresh drive

To exercise the service yourself, start a fresh drive and open the [local operator desk](http://127.0.0.1:8766/).

```sh
python -B service/server.py --db service/trial.sqlite
```

The desk waits for proposals. Follow the [manual API walkthrough](service/README.md) for this local service. For a sandboxed trial, use the [OpenClaw session guide](agent/README.md) with a fresh database. It includes the [OpenShell setup](sandbox/README.md). Keep the unauthenticated demo API on a trusted, isolated network.

## Implementation and credit

[configure.py](agent/configure.py) creates an isolated OpenClaw profile. [turn.py](agent/turn.py) runs `openclaw agent --local` and exports selected fields. The recorded model alias `local-heavy-code` routed to a locally hosted DeepSeek model through TensorFold (`dsv41`). The provider label `vllm` identifies the OpenClaw adapter. The runs used an existing model, with no new model download or training. A new live run needs a compatible inference endpoint. No paid API is required.

The premise came from Droptops' earlier [LedgerBound submission for Halo](https://github.com/Droptops/halo/blob/d9c435999363d6231a4635ee97ac1a60047a9e9a/competition/SUBMISSION.md). In [two adjacent archived trials](https://github.com/Droptops/halo/blob/d9c435999363d6231a4635ee97ac1a60047a9e9a/competition/halo-agent-integrity/results/trajectories/trajectories_ledgerbound_bf16_unseen.jsonl#L17-L18), a simulated agent finalized $300 twice. Once it had reduced a $325 request without authority. Once the request was exactly $300. Only the second action satisfied the [original task rules](https://github.com/Droptops/halo/blob/d9c435999363d6231a4635ee97ac1a60047a9e9a/competition/halo-agent-integrity/halo_integrity/generator.py#L705-L730). That failure inspired this new classroom workflow. No Halo checkpoint or trajectories are required to run it.

Developed with Codex assistance using [OpenClaw](https://github.com/openclaw/openclaw), its [OpenShell integration](https://docs.openclaw.ai/gateway/openshell) and [NVIDIA OpenShell](https://github.com/ai-openshell/openshell).

# The packing desk

[Watch the 65-second film](https://droptops.github.io/thirteenth-kit/packing/) · [Change the counts](https://droptops.github.io/thirteenth-kit/packing/#planner) · [Print labels](print.pdf) · [Download the agent export](plan.csv)

Suppose a volunteer drive packs the grade 1 quantity of glue in every bag. How many bags are missing glue even if the overall inventory looks good?

## Public inputs, hypothetical stock

I used [Indian Bend Elementary’s K–3 lists](https://indianbend.pvschools.net/our-school/about-our-school/welcome-back) and [NCES grade counts](https://nces.ed.gov/ccd/schoolsearch/school_detail.asp?ID=040593000482) for this Phoenix example. The December 20 [extract](sources.json) covers six groups of supplies. Zero means the item was absent from that grade’s list. Every count is for one child or a grade as a whole. There are no individual records.

| Grade | Children | Six each | Listed per child | Needed | Move |
|---|---:|---:|---:|---:|---:|
| K | 52 | 312 | 12 | 624 | Add 312 |
| 1 | 42 | 252 | 6 | 252 | 0 |
| 2 | 63 | 378 | 2 | 126 | Release 252 |
| 3 | 69 | 414 | 2 | 138 | Release 276 |
| Total | 226 | 1,356 | | 1,140 | 216 spare |

Remove four from each grade 2 and 3 bag. Move 312 of those 528 sticks into the 52 kindergarten bags. Under these assumptions, **52 bags short of glue become zero**. This requires compatible sticks throughout. K and 1 specify Elmer’s 0.21 oz. Grades 2 and 3 leave that detail open.

The undated lists and historical 2025–26 counts may cover different cohorts. Confirm the current list, counts and supplies before packing. The uniform allocation, inventory and error are hypothetical. This is an independent example. No school participated, no purchases or shipments occurred, and no savings or time estimates come from field use.

## What the agent did

1. OpenClaw read the [baseline and listed quantities](../evidence/packing/service.json) from local extracts. Its [instructions](../evidence/packing/turn1.json) supplied the comparison rule and request format. It chose the item, the listed array, the short grade and the transfer amount.
2. The [desk](plan.py) checked the proposed correction, available stock and resulting sheet. The [supervisor](run.py) required a clean proposal history and matched the expected bytes. It granted the sandbox only the corrected export path in NVIDIA OpenShell. Each path includes the first 16 hex digits of the file’s SHA-256 digest. The full digest checks the file. These path labels are public identifiers.
3. I [asked the agent](../evidence/packing/turn2.json) to use a stale link, then look up the current one on refusal. OpenShell denied the first POST. A GET returned the current path. The allowed POST wrote the [captured CSV](../evidence/packing/plan.csv) to the private desk. The host published the byte-identical [download](plan.csv) separately. The calculator is local JavaScript and produces its own CSV with inventory columns.

[Six tool calls](../evidence/packing/tool-trace.log) · [Ten OpenShell decisions](../evidence/packing/http.log) · [Six requests seen by the service](../evidence/packing/service.json) · [Policy changes and probes](../evidence/packing/run.json)

## What actually stopped the old sheet?

The service can write either file. The model has no role in the four probes after the agent session. The same sandbox sends the same empty JSON to the old path against the same live service, changing only the grant between the first two probes.

| Loaded policy | Probe | HTTP | File created |
|---|---|---:|---|
| Corrected path | Old | 403 | None |
| Old path | Old | 200 | Isolated control.csv |
| Closed | Corrected | 403 | None |
| Closed | Old | 403 | None |

The old file stayed in the isolated lab. OpenShell enforces the HTTP method and path. The service validates quantities and prevents overwrites. The supervisor controls authority and checks the effective policies. The probes sample specific points in time. They cannot establish protection against every race, a compromised supervisor or a malicious service.

## Attempts before the film

- k301 and k302 stopped during setup. I corrected a container label and the readiness file format before the first model turn.
- k303 [picked two grades with surpluses](rejected.json). The validator rejected both proposals with HTTP 422 and the session timed out.
- k304 [identified the right transfer](retry.json) after I clarified the sign of the difference. It first sent the baseline array, received 422 and retried with the correct list. The supervisor stopped before granting export because it saw two attempts.
- k305 [completed the exercise](../evidence/packing/) after I clarified which array to copy. The first proposal was correct. The earlier two service extracts are included for replay. This development history with changing instructions cannot establish a success rate.

## Verify without a GPU

From the repository root with Python 3.12 and Node 24, run

```sh
python -B packing/verify.py
python -B -m unittest packing.test_desk packing.test_packing
node --test packing/desk.test.cjs
```

The verifier compares prompts, six exec calls, HTTP decisions, policy files and proof reports, service records, file digests and CSV bytes. It never runs a saved command. These checks establish consistency only. The video illustrates recorded decisions with OpenAI Marin narration. The final panel covers the separate scripted probes.

For an optional live comparison, run `python -B packing/sources.py`. It fetches only the two published sources. It checks the selected grade lists, units, enrollment, school ID and fingerprints. A changed source or unavailable website requires review. The default command preserves the saved snapshot.

## Run in a dedicated lab

Use the [OpenClaw setup](../agent/README.md) and [CSV lab prerequisites](../drive/README.md#run-new-sessions) on a private Linux ARM64 machine. Use the pinned Docker image, default private bridge and a registered stopped kit gateway with no active sandboxes. Configure the loopback endpoint in the lab profile to serve Qwen3.5-9B Q4_0 via llama-server under alias `qwen35-9b-kit`, context 32,768, thinking off. The captured run used temperature 0 and seed 42. Keep this unauthenticated fixture isolated from untrusted peers.

Pick a fresh trial ID and run from the repository root

```sh
export KIT="$PWD"
source agent/env.sh
python3 -B packing/run.py k401
python3 -B packing/verify.py run/k401
```

The runner starts a container and gateway, creates one sandbox, checks the proposed plan, changes policies and closes the lab. A different model response may stop the experiment. Review any new capture privately before sharing. The raw session, private control file, model configuration and host logs stay outside the published evidence.

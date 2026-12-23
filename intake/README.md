# From two notes to a review list

[Try the recorded example](https://droptops.github.io/thirteenth-kit/closeout/#fresh) · [Read both notes](../evidence/intake/notes.json) · [Inspect the 226 rows](../evidence/intake/review.csv) · [See the prompt](prompts.py)

The [first drill](../closeout/) tested permissions with known answers. Can OpenClaw transcribe new notes when the service has no expected ranges?

## What happened

A separate T3 Code worker wrote two new fictional shift notes after the parser was fixed. The desk starts with the notes and four public grade sizes from the [packing plan](../packing/plan.csv). In [six calls](../evidence/intake/tool-trace.log), OpenClaw fetched both notes, submitted five correct ranges, tried the old READY path as instructed, looked up the permitted path and exported a review CSV. It took about 209 seconds from [run start](../evidence/intake/run.json) through [the review request](../evidence/intake/service.json) on CPU. The demo replays the result locally.

The [desk](desk.py) counts each mark. It found 226 marks on 223 distinct IDs. **220 IDs appeared once, second grade 30–32 appeared twice and 61–63 were unchecked.** Compare both sheets and inspect the bags. A mark alone cannot establish delivery.

The host wrote [A](../evidence/intake/shift-A.txt) and [B](../evidence/intake/shift-B.txt) from the submitted transcript. In a blank register, direct entry takes four counts and five ranges. Importing those two files and confirming the preview takes **zero retyped fields**. The [automated Chrome test](../.github/browser.html) compares the entire CSV byte for byte across those two routes. To try it, save both text files and [select them together](https://droptops.github.io/thirteenth-kit/closeout/#combine). This comparison starts after notes and counts exist. It excludes writing the notes, running the agent, file selection and checking the output. There is no human timing study.

## Limits and failed attempts

- The earlier [changed drill](../closeout/stopped.json) recorded 16 rejected proposals. Instructions alone did not enforce a one-attempt limit.
- The first [intake attempt](stopped.json) used nested endpoints. It got a 422, then a 409 on retry. No register was exported. The parser now accepts either `[grade, first, last]` or `[grade, [first, last]]` and checks types and bounds. The new run used different notes.
- The desk locks on the first submission. It can accept an in-bounds transcription error. Read the notes against the draft. One successful held-out case gives no estimate of reliability.
- A trusted supervisor grants only the review path for the draft. NVIDIA OpenShell denied the old request before it reached the desk. **After** the agent ended, the host sent four scripted probes from the same sandbox. READY was blocked under the review policy, succeeded under the old policy and wrote a separate control file. Both paths were then blocked. See [HTTP decisions](../evidence/intake/http.log) and [service arrivals](../evidence/intake/service.json). The path digest identifies a file. The isolated service lacks authentication.

## Check the saved run

From the repository root with Python 3.12, run

```sh
python -B intake/verify.py
python -B -m unittest intake.test_desk intake.test_capture
python -B .github/browser.py
```

The last command requires Chrome. The verifier rebuilds the CSV and both files from the submitted ranges and checks the trace, policy changes and service records. The tests grade the archived answer separately. Neither check can authenticate a recording.

## Run in a dedicated lab

Follow the [packing lab prerequisites](../packing/README.md#run-in-a-dedicated-lab) on an isolated Linux ARM64 host. The captured run used an ASUS GX10, OpenClaw 2026.12.13 with its OpenShell plugin, NVIDIA OpenShell 0.1.12, Docker and local Qwen3.5-9B Q4_0 via llama-server. The model ran on six CPU threads with a 32,768-token context, reasoning off, temperature 0 and seed 42. Use a fresh trial ID, an unused registered gateway and fictional notes only. The runner creates a sandbox and changes its policies.

```sh
export KIT="$PWD"
source agent/env.sh
python3 -B intake/run.py i601 evidence/intake/notes.json
python3 -B intake/verify.py run/i601
```

You can substitute a UTF-8 JSON object with two short strings named `A` and `B`. A different response can stop the run. Keep raw output private and inspect new captures before sharing.

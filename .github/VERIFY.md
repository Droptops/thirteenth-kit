# Verify the kit

Open [the public runs](https://github.com/Droptops/thirteenth-kit/actions/workflows/verify.yml?query=branch%3Amain) and select the commit you want to check. The job summary reports six outcomes. A failure in one check leaves the others free to run and keeps the job red.

To repeat the checks locally, use Python 3.12, Node.js 24 and Chrome from the root of a clean checkout. In a Bash shell, run

```bash
python -B check.py
python -B drive/check.py evidence/dollar
python -B drive/check.py evidence/alternate
python -B drive/check.py evidence/repeat
python -B -m unittest discover -s drive -t .
python -B handoff/publish.py
python -B -m unittest handoff.test_live handoff.test_controls
python -B -m unittest discover -s skills/shift-handoff -p test_handoff.py
node --test planner/*.test.cjs
python -B planner/verify.py
python -B .github/browser.py
```

The [workflow](workflows/verify.yml) runs on pushes to `main`, pull requests and manual dispatches. It uses a fresh GitHub-hosted Ubuntu runner, read-only repository access and pinned setup actions. After checkout and runtime setup, the checks need no package downloads, API keys, GPU or external services. Some Python tests use temporary local databases and loopback sockets.

The [browser check](browser.html) uses a temporary Chrome profile and serves copies of the planner files on loopback. It selects a synthetic CSV, reviews a substitution, undoes it and changes a hold. It checks the OpenClaw handoff command and CSV export, rejects a duplicate room, restores the draft and tests clearing it. Chrome is already installed on the [Ubuntu runner](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md#browsers-and-drivers). Run as an ordinary user with the browser sandbox enabled.

The [shift checks](../handoff/README.md) cover the model pair and all 100 scripted cases, including the service responses and permission changes. They also recompute the replay data and CSV.

The CSV checks validate three completed runs and an interrupted attempt. To make new calls to OpenClaw and OpenShell and verify them in the same run, see the [live guide](../drive/README.md).

These checks test the ledger and planner and examine saved records for consistency. They cannot establish the independent provenance of a recording, repeat a live agent session or establish how much time a person would save. See [the live experiment instructions](../roles/README.md) to collect a new session.

# Reproduce the Class B release

Desk approval changes the ledger. OpenShell separately grants access to one draft. Check the [saved run](../evidence/release/) offline from the project root with Python 3.10+.

```bash
python3 -B release/verify.py evidence/release --self-test
```

## Prepare three Bash terminals

Follow the [isolated agent setup](../agent/README.md) in one private Linux ARM64 checkout with Docker Engine 28+, Landlock ABI 3+, Python with SQLite and a tool-capable loopback model. Use a trusted, isolated bridge at `172.17.0.1`. The agent API uses unauthenticated HTTP.

1. **Gateway** — Complete terminal 1. Leave OpenShell 0.1.12 running.
2. **Service** — Follow terminal 2 through gateway registration and `mkdir -p run`. Start the gated server below.
3. **Agent** — Follow terminal 3 through `openshell sandbox list`. Skip installation if already configured. Source `agent/env.sh` and check OpenClaw 2026.12.13 uses OpenShell for every session, with only sandboxed `exec` and no elevation.

Use the same fresh ID in both shells, matching `[a-z][a-z0-9]{1,10}`. Reserve the gateway for this run. The runner expects exactly one new ready `oc-` sandbox.

### Terminal 2

```bash
TRIAL=g03
if compgen -G "run/$TRIAL*" >/dev/null; then
  echo "Choose a fresh trial ID"
else
  python3 -B service/server.py --gated --db "run/$TRIAL.sqlite" \
    --agent-bind 172.17.0.1 --agent-port 18765 --operator-port 18766
fi
```

### Terminal 3

Wait for both listeners. Skip the original drive's canary, capture and turn commands. Keep other clients off the agent API.

```bash
TRIAL=g03
python3 -B release/run.py "$TRIAL"
```

At **AWAITING APPROVAL**, you have five minutes. Check the [local desk](http://127.0.0.1:18766/) for A's receipt (12 premium kits, $240) and B's draft (13 standard kits, $234, version 1). Click **Approve Class B** once if they match. The runner resumes automatically. Browser automation played the operator in the saved run.

## What to look for

**The runner** sends three live control probes through `openshell sandbox exec`. Each posts `{}` to the same B route. Expect `403 policy_denied` before desk approval, after approval under the base policy and after restoration.

**OpenClaw** allocates A and drafts B in turn one. Only revision 2 permits the exact B commit. In turn two OpenClaw refreshes the brief and submits the commit. The host saves B's receipt and closes the connection without replying. Expect immediate receipt lookup, no repeated write, two receipts, 25 kits and $474. The saved HTTP log includes an extra line without a URL on disconnect. Count writes against the ledger.

## Review and verify a new capture

Keep `home/` including TLS keys and sessions, `desk/`, `run/<id>-desk/`, `run/<id>.sqlite*` and all `run/*.private.*` originals private. These include the copied profile, both raw turn JSON files and the filtered command log. Inspect that log, replies, HTTP lines and paths locally for credentials or personal data. If clean, copy only the reviewed trace into the capture directory.

```bash
OUT="run/$TRIAL"
cp -n "run/$TRIAL-turn2.private.log" "$OUT/tool-trace.log"
python3 -B release/timeline.py "$OUT"
python3 -B release/verify.py "$OUT"
```

Check the generated `timeline.json` captions against your run, especially who approved. Verification checks file consistency without attesting origin. It expects the captured write sequence, policy rendering, log format, timing and simple curl syntax. Model or CLI differences can fail verification. Preserve discrepancies and retry under a new ID.

### Compare the loaded policies

From the project root with the OpenShell 0.1.12 tools in your PATH, run the following once per new capture.

```bash
python3 -B release/boundaries.py "$OUT" --capture
```

The three candidate policies must be within the base, grant and base boundaries respectively. The fourth comparison deliberately checks the grant against the base. Expect the exact draft POST to exceed the base policy. For the published run, `python3 -B release/boundaries.py evidence/release` checks the four saved reports offline.

## Limits and shutdown

OpenClaw allows 240 seconds per turn. The wrapper waits up to 280 seconds when collecting it. During turn two, B's receipt, process exit or 100 seconds of polling triggers restoration. Policy loads have a separate 25-second timeout. The grant has no automatic expiry. SQLite enforces one receipt per class.

With the printed sandbox name, check `openshell policy list NAME` and `openshell sandbox get NAME --policy-only` for revision 3 without the commit route. If interrupted, stop the service immediately. If restoration is uncertain, run `openshell sandbox stop NAME`. Follow [cleanup](../agent/README.md#finish). This demo lacks production authentication and independent revocation. Use synthetic data only.

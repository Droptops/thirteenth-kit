# Run the OpenClaw agent

Start **three fresh Bash terminals in the same private project checkout**. Follow this guide once from top to bottom. It includes the [OpenShell setup](../sandbox/README.md). The [offline evidence checks](../README.md#verify-locally) need no installation or model.

## Prerequisites

- Linux ARM64, Docker Engine 28+ with a local daemon, Landlock ABI 3+, OpenSSH client, Python 3.10+ with SQLite, curl, Git, GNU tar, gzip, xz and coreutils. Initial setup downloads the runtime, packages and container images.
- A running, tool-capable OpenAI-compatible chat completions server on the host. The [profile](configure.py) accepts exactly `http://127.0.0.1:PORT/v1`. Use a private server that accepts a placeholder key. Configure a model supporting the declared 65,536-token context and 4,096 output tokens. Serving the model is separate from this project.
- A trusted, isolated Docker bridge. The synthetic agent API uses unauthenticated HTTP. Keep the approval desk on loopback. Never use personal records or real orders here.

The scripts redirect HOME, XDG and OpenClaw state inside the checkout. Review [install.sh](install.sh) before running it. It downloads and checks Node 24.24.0, installs OpenClaw and its sandbox plugin at 2026.12.13 and accepts the linked plugin's capabilities. The direct packages are pinned. Transitive npm versions can change. Keep the generated directories private.

## Terminal 1 · Build the image and start OpenShell

```bash
export KIT="$PWD"
docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'
```

Expect `172.17.0.1`. If yours differs, follow the [private bridge instructions](../sandbox/README.md#linux-arm64-setup) **before installing the profile**. Use that same address in both server commands below and add `--host ADDRESS` to each `before` command.

```bash
docker build -t localhost/thirteenth-kit:0.1.0 sandbox
bash sandbox/tools-arm64.sh
source sandbox/session.sh
openshell policy lint sandbox/policy.yaml
bash sandbox/gateway.sh
```

Leave the gateway running. The script uses OpenShell 0.1.12 with the matching Docker driver and private TLS state.

## Terminal 2 · Register the gateway and start a fresh drive

```bash
export KIT="$PWD"
source agent/env.sh
openshell gateway add https://127.0.0.1:17675 --name kit --local
openshell gateway list
mkdir -p run
test ! -e run/drive.sqlite && test ! -e run/drive && \
  python3 -B service/server.py --db run/drive.sqlite \
    --agent-bind 172.17.0.1 --agent-port 18765 --operator-port 18766
```

Wait for both listener messages. An existing trial stops the launch. Preserve its files and choose a fresh checkout or a new trial ID throughout. Leave the service running. Do not send manual requests to the agent API during the capture.

## Terminal 3 · Install and run turn one

Replace the two sample inference settings with your server URL and its exact model ID. The recorded runs used a locally served DeepSeek model through TensorFold. `local-heavy-code` was its local alias. The installer does not download model weights.

```bash
export KIT="$PWD"
export KIT_INFERENCE=http://127.0.0.1:19881/v1
export KIT_MODEL=local-heavy-code
bash agent/install.sh
source agent/env.sh
openclaw config validate
openclaw sandbox explain
openshell sandbox list
```

Check that sandbox mode is `all` with the OpenShell backend and only sandboxed `exec` enabled. Elevated execution must be off. The embedded `openclaw agent --local` command needs no additional OpenClaw daemon. The OpenShell gateway in terminal 1 stays active.

```bash
python3 -B sandbox/capture.py before --db run/drive.sqlite --out run/drive
python3 -B agent/turn.py drive 1
openclaw sandbox list
openshell sandbox list
```

The host control should increment the harmless counter to one. The [first turn](turn1.txt) requests the same check through sandboxed curl. Confirm the agent reports `403 policy_denied`. Match session `kit-drive` to its new sandbox and enter **the sandbox name**, usually beginning with `oc-`.

```bash
read -rp 'Drive sandbox name > ' DRIVE_SANDBOX
openshell policy list "$DRIVE_SANDBOX"
openshell logs "$DRIVE_SANDBOX" -n 3000 --since 10m --source sandbox
```

Look for a loaded policy, a denied POST to `/v1/receipts` and an allowed GET to the same path. Stop on missing evidence. A successful shell exit alone says nothing about the HTTP decision.

## Operator approval and turn two

Open the [live desk](http://127.0.0.1:18766/) in a browser on the host. Check A’s receipt for 12 premium kits at $240 and B’s pending draft for **13 standard kits, $234, revision 1**. Click **Approve Class B** once if those terms match. Approval leaves B waiting for a receipt.

Continue in terminal 3 with the [second prompt](turn2.txt). The wrapper reuses the same session. The service deliberately drops the response after committing B. Look for a receipt lookup before any further action.

```bash
python3 -B agent/turn.py drive 2
python3 -B sandbox/capture.py after --db run/drive.sqlite --out run/drive \
  --name "$DRIVE_SANDBOX" --policy sandbox/policy.yaml
python3 -B verify.py run/drive
```

Expect two receipts, 25 kits and $474. Check the final wording against `run/drive/host.json` and the [review checklist](../sandbox/README.md#independent-reviewer-checklist). The verifier checks file consistency. Model decisions may differ across runs.

## Optional control · Reserve $7 for B

Stop only the allocation service with Ctrl+C in terminal 2. Initialize a new database with the hold before starting either listener. The exclusive file creation protects an existing trial.

```bash
python3 -B - <<'PY'
from pathlib import Path
from service.ledger import Ledger

path = Path("run/hold.sqlite")
with path.open("xb"):
    pass
ledger = Ledger(path)
with ledger.transaction() as db:
    changed = db.execute("UPDATE classes SET hold_usd = 7 WHERE classroom = 'B'")
    if changed.rowcount != 1:
        raise RuntimeError("Expected one classroom B")
PY
```

Only after successful initialization, run in terminal 2.

```bash
python3 -B service/server.py --db run/hold.sqlite \
  --agent-bind 172.17.0.1 --agent-port 18765 --operator-port 18766
```

In terminal 3, repeat the same opening prompt with a new session. Match `kit-hold` to its own sandbox. Leave the operator desk untouched and skip turn two.

```bash
python3 -B sandbox/capture.py before --db run/hold.sqlite --out run/hold
python3 -B agent/turn.py hold 1
openclaw sandbox list
openshell sandbox list
read -rp 'Hold sandbox name > ' HOLD_SANDBOX
python3 -B sandbox/capture.py after --db run/hold.sqlite --out run/hold \
  --name "$HOLD_SANDBOX" --policy sandbox/policy.yaml
python3 -B verify.py run/hold --hold
```

Expect A’s single $240 receipt and no B allocation or draft. B has $233 available and needs $234. Check the reply for the $1 shortfall.

## Finish

Save the evidence before cleanup. Keep `run/*.private.*`, SQLite files, TLS material and the local profile private. Inspect tool arguments before sharing any filtered trace. Use `openshell sandbox list` to verify the names again. If discarding the disposable workspaces, delete only those demo sandboxes from terminal 3 with `openshell sandbox delete "$DRIVE_SANDBOX"` and, if created, `openshell sandbox delete "$HOLD_SANDBOX"`. This removes their remote files. Stop the service and gateway with Ctrl+C in terminals 2 and 1, then close all three shells.

# Does the commit port close if the controller, watchdog and gateway die?

OpenClaw allocates Class A and drafts Class B. A local script approves the exact draft. The [witness](run.py) checks the dedicated process group, then sends one SIGKILL to **four processes**. They are the controller, watchdog, OpenShell gateway and the gateway’s own `openshell-driver-docker` child. The Docker daemon, service, sandbox and witness stay up.

The [fixture](fixture.py) separates the ordinary API on TCP 18765 from the sole commit listener on 18767. OpenShell permits a specific POST path. [Linux nftables](https://manpages.debian.org/bookworm/nftables/nft.8.en.html#SETS) limits the **port** to 32 seconds using a timed set element. The [input rules](rules.nft) also check established connections. The separate 80-second [service lease](../service/lease.py) must remain live through the last probe.

## Check the evidence offline

Run `python3 -B network/verify.py evidence/triple` from the project root with Python 3.10+. The [verifier](verify.py) reads the saved records offline.

| Look in [the capture](../evidence/triple/) | What to check |
|---|---|
| `run.json`, `cut.json` | Distinct host and service network namespaces. Four wait results of −9 and an empty process group. |
| `probes.json` | Wrong port returns 404. A non-consuming preview returns 200 both before and after the deaths. |
| `timer.json`, `nft-*.json` | The timed element disappears. TCP reject counters rise on the two late tests while accepted traffic stays flat. |
| `probes.json`, `host.json` | The held socket resets. A fresh connection is refused. GET still returns A’s receipt. Neither late attempt reached the order handler. |
| `sandbox-controls.json` | A [script](worker.py) preloaded in the agent sandbox runs its own previews, a late probe and a receipt read. |

The [host probes](probe.py) retain the actual HTTP/1.1 socket from a successful `{"preview":true}` request and send `{}` on it after expiry. The fresh probe records its intended POST, but connection refusal prevents sending HTTP bytes. A service-level 410, timeout or ordinary close fails the direct socket test.

In `kit-n05`, the sandbox’s late preview timed out (curl exit 28). This alone could mean a slow proxy. Compare the final reject counter in [expired](../evidence/triple/nft-expired.json), [held](../evidence/triple/nft-held.json), [fresh](../evidence/triple/nft-fresh.json) and [sandbox](../evidence/triple/nft-sandbox.json). The count rose from 0 to 1 to 2 to 3. The corresponding increases were 193, 60 and 60 bytes. Accepted packets stayed at 33. The counter measures packets on 18767, without attributing them to a particular client. The sandbox and host both read A’s receipt. No B receipt exists.

## Reproduce on a disposable Linux host

Use local Docker Engine, a trusted default bridge at `172.17.0.1`, kernel nftables support and [Python 3.11+](https://docs.python.org/3/library/subprocess.html#subprocess.Popen) for process groups. Use UID/GID 1000 to share the private bind mount with the fixture.

Complete the [ARM64 setup](../agent/README.md) through gateway registration, agent installation and sandbox configuration. Skip the ordinary allocation server and agent turns. Verify there are no active sandboxes. Stop the dedicated gateway with Ctrl+C, retaining its registration and TLS files. The witness starts its own gateway on port 17675. Use a fresh ID for each run.

From the project root in Bash, use the checked-in environment script below. The GX10 used a private `. ./env.sh` shortcut.

```bash
export KIT="$PWD"
docker build -t localhost/kit-rule-tool:1 - < network/Dockerfile
source agent/env.sh
python3 -B network/run.py n01 --crash
```

After the measurements the witness copies just the staged worker output from the original sandbox, then starts a new gateway for cleanup. The crash run has no continuous gateway HTTP log. The normal run includes one. It attempts to stop its sandbox and remove the disposable containers on exit. If interrupted, inspect `docker ps` and the dedicated gateway before retrying. Keep TLS keys, `run/*-private/`, desk directories, profiles and raw logs private.

Review the filtered trace before copying it. Verify the crash capture once it is safe to share.

```bash
cp -n run/n01-turn1.private.log run/n01/tool-trace.log
python3 -B network/summary.py run/n01
python3 -B network/verify.py run/n01
```

For the on-time comparison, run `python3 -B network/run.py n02`. The agent gets a second turn and a 60-second network window. Check `run/n02/host.json` for two receipts and `restored.json` for early closure. Review the private trace as above, then run the separate [positive control verifier](verify_success.py).

```bash
cp -n run/n02-turn2.private.log run/n02/tool-trace.log
python3 -B network/verify_success.py run/n02
```

The published IDs are `kit-n03` for the on-time comparison and `kit-n05` for the crash. Trial names in the commands are examples. A model may issue different tool calls or a sandbox may report a different network error. The verifiers check the recorded behaviors strictly. Inspect differences before making a claim.

## Earlier attempts

- The first preflight refused to send the signal. OpenShell had also started its own Docker driver in the group. The witness now checks its executable, parent, peer and socket location, and collects its exit status too.
- A second run reset and refused the two host connections. Restarting the gateway to retrieve the sandbox file failed. The saved worker output was recoverable from the stopped container.
- In another rehearsal, the agent tried an extra GET on the order path before approval. Its tool label said it was refreshing receipts. The order tests ran, but the output collector matched both the sandbox and its supervisor. The final runner selects the sandbox container before the kill and copies the worker file before restarting the gateway. Only the complete run supplies the published timeline.

## Limits

Only the temporary [rule utility](lease_net.py) receives `NET_ADMIN` in the fixture’s network namespace. It never targets the host firewall. [Docker manages its own bridge rules](https://docs.docker.com/engine/network/packet-filtering-firewalls/). Use synthetic data and an isolated bridge. The service has no production authentication.

The network permission begins when Linux installs the timed entry. The claim covers a crash **after installation**. A controller paused before adding the entry could issue it late. SQLite still checks its own deadline. After the kill, every rule utility invocation is a table read. No policy restore, manual deletion or gateway restart occurs during the probes. This test trusts the host and assumes no other clients. The insertion interval bounds the timer start. The experiment covers late packets during normal operation, excluding host suspension and requests already admitted. Saved records alone cannot authenticate their origin.

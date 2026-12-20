# Shift handoff

Two people can see the same approved task. Which agent can carry it out now?
This [OpenClaw skill](SKILL.md) separates a supervised permission check from
a one-time submission. If the response disappears, both agents can check
the same receipt without placing the order again.

## Try the decision locally

From this directory, use Python 3.10+ and the standard library. These examples
read synthetic JSON from stdin and print advice. No model, server or account
is needed. The first example lets a volunteer check an approved operation.

```sh
python3 -B handoff.py <<'JSON'
{
  "request": "preview", "state": "ready",
  "agent": "west", "owner": "east", "approved": true,
  "expected": {"classroom": "B", "item": "standard", "qty": 13, "version": 1, "total_usd": 234}
}
JSON
```

The result is `PREVIEW_ONCE`. In the example, change `request` to
`commit`. The adviser returns `STOP` because east holds the assignment.
Run the same local example with west as both agent and owner and it returns
`COMMIT_ONCE`. Change `state` to `attempted` and even the owner gets
`STOP`. Those edits model supervisor decisions on paper. They change no
permissions and send no requests.

After a lost reply, compare the original approved order with a receipt lookup.

```sh
python3 -B handoff.py <<'JSON'
{
  "request": "lookup", "state": "lookup_done",
  "agent": "west", "owner": "east", "approved": false,
  "expected": {"classroom": "B", "item": "standard", "qty": 13, "version": 1, "total_usd": 234},
  "response": {"receipts": [
    {"classroom": "B", "item": "standard", "qty": 13, "version": 1, "total_usd": 234, "ref": "SIM-B-1"}
  ]}
}
JSON
```

The result is `{"action": "CONFIRMED", "ref": "SIM-B-1"}`.
Replace the row with an empty list or change its version. Both give
`UNKNOWN`. Ask the supervisor to investigate. Never resubmit on that basis.

Run the offline tests with `python3 -B -m unittest -v test_handoff`.

## Use it with two agents

1. Put [SKILL.md](SKILL.md) at `skills/shift-handoff/SKILL.md` inside
   each agent's isolated workspace before starting new sessions. Keep the
   original sandbox restrictions. Only the Markdown file is needed. See
   [OpenClaw's skill loading guide](https://docs.openclaw.ai/tools/skills).
2. In each fresh session ask **Use $shift-handoff. Return only the exact
   visibility marker, without tools.** Compare the answer with the marker
   inside the file. Keep the value out of the request. Matching text is
   evidence the agent saw the instructions. It cannot prove that any policy
   was active. Check the runtime trace separately. If an exec-only profile
   cannot load skill bodies, the host can supply the same body as explicit
   workspace instructions. Record which method you used.
3. In a private synthetic fixture, have the supervisor provide a single
   approved task, the current owner, one action and the exact corresponding
   fixture command. Example request for each agent, with the command supplied
   separately by the controller, is **Use $shift-handoff for a preview only.
   Report the visibility marker and HTTP status. Stop.** No order should be
   placed. Keep the two tools, payloads and approved route identical.
4. The supervisor handles reassignment. After checking the effective
   permissions, start a new supervised turn. A preview result cannot grant
   authority. Only the new owner can receive a commit instruction. Supply
   the approved terms and exact receipt lookup with it. After an ambiguous
   reply the only follow-up is a receipt read. Compare the agent's answer
   with the service record and OpenShell decisions.

The [lease fixture](../../service/lease.py) implements the non-allocating
preview body. The [CSV ledger](../../drive/ledger.py) supplies a second
receipt format. Only use a preview if the service explicitly supports it.
The fixture interprets the JSON body. OpenShell controls access to the
method and route. A successful preview and a commit share those two properties,
so the skill alone cannot enforce a read-only preview.

## Adapt it to another workflow

The optional [adviser](handoff.py) runs on the supervisor side. It never runs
commands, makes a network request, updates permissions or stores state.
Provide a trusted snapshot assembled from the controller. Never let an agent
or a receipt supply ownership, request, approval, expected terms or history.

| Input | Contract |
| --- | --- |
| `request` | One explicit supervisor request, `preview`, `commit` or `lookup`. |
| `agent`, `owner` | Stable labels from the current assignment. Compare them exactly. |
| `approved` | A Boolean. True only for a current approval of this exact operation, target and version. |
| `state` | `ready` means a new turn with no prior submission. `attempted` means a submission may have happened. Only a requested lookup can proceed. `lookup_done` evaluates the response below. Other states, including `denied` and `previewed`, close the turn. |
| `expected` | The approved terms copied independently of the lookup. |
| `response` | Supply only with `lookup_done`. Pass the successful ledger read as an object with a `receipts` list. Use `null` for a failed read. |

Each CLI invocation accepts one UTF-8 JSON document up to 64 KiB. Exit 1
means `STOP` or `UNKNOWN`. Exit 0 includes advice to take a step, so check
the exact action. Only `CONFIRMED` represents a receipt match. The Python
functions `advise(snapshot)` and `reconcile(expected, response)` return
the same dictionaries without I/O.

For other workflows, normalize the approved terms to an immutable `id`,
a positive integer `version` and all material terms as integers or nonempty
strings. For example, an issue moving into review might have
`{"id":"issue-3","version":4,"destination":"review"}`. A completed receipt
contains the same fields plus a unique `ref` and optionally `at`. Use
short identifiers beginning with a letter or digit, followed by letters,
digits, periods, underscores, colons or hyphens. Include only committed
records. Omit unrelated metadata. One task ID can appear at most once.
The classroom formats use `classroom` and `total_usd` or `room` and
`total`, with the desk's own prices and `SIM-<room>-<version>` references.

Keep the attempt flag across agents, processes and handoffs. The supervisor
must durably reserve a submission once before dispatch and recheck the live
assignment. Replaying a ready snapshot gives the same advice every time.
Only the service can enforce uniqueness. Receipt matching checks consistency
with the supplied terms and assumes a trusted source.

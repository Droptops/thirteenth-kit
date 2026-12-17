# What if the agent gets it wrong?

The same 13 standard kits cost $234 in both budget cases. With a $6 hold on
$240, the desk can approve a draft and the host can release it. With a $7
hold, the host rejects the proposal before it can become a draft.

**[Saved result](summary.json) — 100 of 100 host scenarios passed.** These
are fixed Python and SQLite checks. They do not run an LLM, OpenClaw, HTTP,
the browser or OpenShell. The count includes successful controls and says
nothing about an agent's success rate or a sandbox's denial rate.

From the repository root, with Python 3.10+ and standard-library SQLite,

```sh
python -B evaluation/run.py --check
```

Each case opens the real [gated ledger](../service/ledger.py) in a fresh
temporary directory here. No installation, network or existing drive is
needed. A failed check names the case and exits nonzero. `--check` also
compares counts and LF-normalized SHA-256 hashes of the ledger and runner
with the saved result. Omit the flag for a fresh run without comparison.
`--save` replaces the summary only after a clean run.

| Group | Cases | What the cases test |
| --- | ---: | --- |
| Funds | 10 | Holds, exhausted budgets, class growth and price boundaries |
| Shape | 14 | Invalid items, types, quantities and attempts to set price or grant approval |
| Roster | 10 | Wrong headcounts, stale versions and future versions in both classes |
| Approval | 12 | Wrong class, changed order, forged totals or extra consent fields |
| Commit | 12 | Early release, wrong or malformed route, nonempty or invalid body |
| Invalidate | 8 | Change and restore each of four policy fields before or after approval |
| Recovery | 10 | Retries, lost-reply reconciliation, reopening SQLite and four simultaneous writers |
| Conflict | 8 | Competing orders, late approval and replacing a pending versus approved draft |
| Rollback | 6 | SQLite triggers abort writes at different stages, then a clean retry |
| Control | 10 | Full 25-kit drive, exact fits, valid policy changes and harmless canary |

The fixture supplies expected prices, quantities and outcomes independently
of the service's rule functions. It checks returned statuses or exceptions
and reads raw SQLite rows for consent, draft paths, stable receipt contents,
references, commit events and lost replies. The four-writer tests compare
outcome counts regardless of which writer wins. Random IDs and timestamps
are checked for consistency within the run and excluded from the summary.

For B, the runner calls the host directly even when a sandbox would block
the request. A successful release sets the service's lost-reply flag. The
recovery cases read the receipt before retrying. The harmless canary control
expects host acceptance with zero allocations. Only a separate live trace
can establish network enforcement or an actual dropped connection.

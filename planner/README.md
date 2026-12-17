# Can every classroom get a full box?

[Open the three-room example](https://droptops.github.io/thirteenth-kit/planner/index.html?example) · [Download the example](example.csv) · [Time yourself](https://droptops.github.io/thirteenth-kit/planner/trial.html) · [Public checks](https://github.com/Droptops/thirteenth-kit/actions/workflows/verify.yml)

**Try changing one dollar.** A can afford 12 premium kits. Include the standard kits for B. That covers 25 of 38 students for $474. C has 13 students too, but $7 of its $240 is reserved. Even the $18 option needs $234. Change the example hold to $6. C now needs a decision. Include its standard kits and print the draft for all 38 students at $708.

## Your own roster

Export a spreadsheet as comma-separated UTF-8 CSV. Select **Choose CSV** or open [index.html](index.html) in a downloaded checkout. No sign-in, model, network connection after loading, or automatic storage is required. Use anonymous codes only. The planner checks the format but cannot recognize personal information in a code. Keep names and identifiers out. Files you explicitly save or print stay wherever you put them.

| Column | Meaning |
| --- | --- |
| `room` | Unique code. One to three capital letters followed by zero to three digits. Treat as text in spreadsheet software. |
| `students` | 1–500 students per room. |
| `cap` | Budget in whole US dollars from 0 to 1,000,000. |
| `hold` | Whole dollars reserved for other costs, from 0 to the cap. |

Use the exact header `room,students,cap,hold`, then 1–200 rooms, up to 64 KiB. No currency symbols, spaces, leading zeroes in numeric fields, decimal points or extra columns. Export again as CSV if you have an XLSX file.

The planner subtracts each hold and tries $20 premium first. A full $18 standard order needs review. A short room shows the minimum additional funding and contributes zero planned kits and spend. Other rooms keep their own budgets. A changed hold resets that room’s review. The browser runs [the shared calculator](core.js) locally. It cannot place orders or issue receipts. The [OpenClaw order workflow](../roles/) runs separately on synthetic data.

Print the draft or download the plan CSV. The report distinguishes proposed amounts from planned amounts. To return later, **save the roster CSV**. Reopening a roster keeps the updated holds and requires fresh reviews. An invalid file hides the old draft until you explicitly restore it.

## Manual entry and review

The [personal exercise](trial.html) starts a timer on each Start click and stops it on a valid finish. It pairs two different four-room rosters with matched price boundaries and comparable headcounts and holds. The first method and roster assignment are randomized. Retrying switches the first method. Both rounds require checking four rooms. By hand you enter four decisions and four dollar totals. The assisted round fills those eight fields using the same planner. You can correct them before checking each row.

After both rounds, the browser shows elapsed time, your actual answers and the key. A wrong decision or total counts once per room. The [exercise](trial.js) builds the answer key from the case design separately from the calculator. Practice, attention, interruptions and input devices matter. File preparation, approval and fulfillment are outside the timed task. No scores are transmitted.

For a [single UI check](automation-example.png), a Codex agent worked out the first four answers and used Playwright to enter them in Chrome, then reviewed four suggestions. The timer showed 4.452 s and 3.294 s respectively, zero wrong rooms in either round. This test used automated form entry and included model and tool latency. The agent had helped build the calculator. **We have no human study or estimate of staff time saved.**

## Eight live OpenClaw sessions

I also tested whether adding suggestions helps the model. Each pair received the same six synthetic rooms. OpenClaw had to read the sheet through a single sandboxed tool call and return the item and order amount for each room. The raw arm is called `manual` in the files. The same model did both tasks.

| Roster | First | Raw sheet | With suggestions | Raw minus assisted | Wrong rooms, raw / assisted |
| --- | --- | ---: | ---: | ---: | ---: |
| [1](cases/1.csv) | Raw | [13.881 s](records/01.json) | [14.677 s](records/02.json) | −0.796 s | 0 / 0 |
| [2](cases/2.csv) | Assisted | [16.496 s](records/04.json) | [15.330 s](records/03.json) | +1.166 s | 0 / 0 |
| [3](cases/3.csv) | Assisted | [15.687 s](records/06.json) | [15.783 s](records/05.json) | −0.096 s | 0 / 0 |
| [4](cases/4.csv) | Raw | [13.739 s](records/07.json) | [15.697 s](records/08.json) | −1.958 s | 0 / 0 |

**Both scored 24/24. Prefill took 0.446 s longer at the paired median.** It was slower on three of four pairs. Each recorded turn made one worksheet request. Four pairs on a single local model are too few to separate a small effect from startup variability. No model cache flush or dedicated inference benchmark was attempted. The correct prefills here do not test whether an agent would catch a bad suggestion.

The [method](cases/method.md), [prompt](cases/prompt.txt), data, policy and calculator were fixed before collection. Each CLI invocation starts a fresh OpenClaw session with its own OpenShell sandbox. The [read-only policy](cases/worksheet.yaml) allows curl to get one worksheet path. Both arms validate CSV through the same Node program on request. The assisted arm also runs the browser calculator inside that program. A monotonic host clock includes CLI startup, sandbox creation, worksheet generation and the answer. Gateway startup, trace export and teardown are outside that interval.

During setup, p01 stopped after 26.510 s before a sandbox could be created. OpenClaw required a private operator copy of the policy. There was no worksheet read or matching second run. I corrected file permissions by making a private copy, then ran the complete p02 series with unchanged inputs. The table includes every session in that series.

## Reproduce

From the repository root, use Python 3.10+ and Node 24. The [public workflow](../.github/VERIFY.md) also checks the original order evidence and tests the browser in Chrome.

```bash
node planner/worksheet.cjs assisted < planner/example.csv
node --test planner/*.test.cjs
python -B planner/verify.py
```

The Python [checker](verify.py) independently computes affordable unit prices, checks every field and tool trace against the corresponding input, compares the times and verifies the published record digest. It tests altered records too. A digest here checks consistency with this revision. It cannot authenticate how the data was captured.

For a **fresh model run**, follow the [lab setup](../agent/README.md) through installing the session-scoped OpenClaw profile. Use an isolated Linux ARM64 lab, Python 3.12, Node 24, OpenClaw 2026.12.13, OpenShell 0.1.12, the configured local model alias `local-heavy-code`, a registered but stopped dedicated gateway and a private Docker bridge at `172.17.0.1`. Keep the order server stopped. The synthetic worksheet listener needs port 18765. Use a fresh series ID and no concurrent sandbox users.

```bash
export KIT="$PWD"
source agent/env.sh
python3 -B planner/run.py p03
python3 -B planner/verify.py run/p03
```

The [runner](run.py) uses only the fixed synthetic cases. Keep generated profiles and raw outputs private. Inspect any failed session and retain the timing and logs in the lab. A new series can differ in timing, answers and tool use.

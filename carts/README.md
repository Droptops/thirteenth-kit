# 36 jam sets, two wrong bags

[Watch the 61-second demonstration](https://droptops.github.io/thirteenth-kit/carts/#film) · [Make a printable pick list](https://droptops.github.io/thirteenth-kit/carts/#work) · [Inspect the agent's six calls and four scripted probes](https://droptops.github.io/thirteenth-kit/carts/#trace)

## Could the agent solve a new slip?

[Try 24 fictional tickets](https://droptops.github.io/thirteenth-kit/carts/field/) · [Inspect the first answers, failures and revised desk](field/README.md)

The film gives OpenClaw a call sequence. The blind test gives it one job and an API reference. OpenClaw got 19 of 20 unique splits and held two of four unresolved tickets. Its two guesses led to a new desk that checks how many possible allocations fit the rules.

## One list for four orders

Use four labeled positions on a cart. For example, the [second line](example/exact.csv) says to pick 18 of product 22632 and put six in each of B01, B04 and B05. The other position gets none. Check the split before ticking the line. Compare with [arrival order](example/fifo.csv). The same twelve orders take 13 lines instead of 17. All 152 units still have to be sorted.

You can enter a group of up to twelve orders in your browser. Give each order a local ID in sequence and enter one allocation per line. Skip names and addresses. Print the list or save the CSV. Changes clear the ticks. Keep different groups separate because the bag numbers restart. The browser runs locally. It does not contact a model or send orders.

## A reproducible test with historical gift orders

I fixed the [comparison](protocol.md), [planner](plan.js) and [auditor](audit.py) in [8b409c1](https://github.com/Droptops/thirteenth-kit/commit/8b409c190a572f5684fe2e6118bddb63c9c6ffcc) before running the September–November 2011 test. A line is a product on one cart, including how to split it. The 5,640 qualifying orders cover 78 dates, 504 groups and 1,435 carts. All methods get the same group boundaries, orders and four positions per cart. The 76 short groups stay in arrival order.

| Method | All lines | Repeat lines | Lines in the separate small-order replay |
| --- | ---: | ---: | ---: |
| Next four in time order | 119,891 | 10,762 | 1,464 |
| Earliest, then greatest product overlap | 116,662 | 7,533 | 1,457 |
| Best of 5,775 groupings of twelve | 114,965 | 5,836 | 1,456 |

- The best grouping saved 4,926 lines (4.1%) over arrival order and 1,697 (1.5%) over overlap. It beat those methods in 428 and 356 of the 428 full groups respectively, tying otherwise. Among equally short lists it minimizes orders moved between carts.
- Each product must occur at least once per group. Subtract those 109,129 first occurrences from each method’s overall line count to get repeat lines. The 45.8% reduction applies only to repeats relative to arrival order.
- Python checked every CSV against 125,109 order and product allocations covering 1,482,983 units. On the first line of each eligible optimized list, I moved one unit to another bag on the cart. This kept the product total correct. The checker rejected 502 of 502 altered lists specifically for incorrect bag quantities. Two groups had one order.
- Restricting orders to 24 units or fewer and regrouping leaves 508 orders in 82 groups. Just six groups were full. The gain shrank to eight lines versus arrival order and one versus overlap. This subset overlaps the main test.
- These are generated document counts. There are no measured packing times, walking distances, release times or container volumes. Large wholesale orders may require staging lanes. Grouping could add waits or sorting work. In particular, 2,124 orders were assigned to a different cart than in arrival order. No retailer or volunteer field trial took place.

### Check the result

Use Python 3.12, Node 24 and the repository root. The offline commands check saved totals and invariants, the example, an exhaustive oracle on test cases, the recorded session and the browser. The last command needs Chrome.

```sh
python -B carts/verify.py
python -B -m unittest carts.test_audit carts.test_release
node --test carts/plan.test.cjs
python -B .github/browser.py
```

For a full independent rerun, download the public data **outside this repository**. The raw file contains customer identifiers. Do not commit it. On a Unix shell with curl installed, run

```sh
folder=$(mktemp -d)
curl --fail --location https://archive.ics.uci.edu/static/public/352/data.csv --output "$folder/retail.csv"
python -B carts/benchmark.py "$folder/retail.csv"
```

The [loader](source.py) checks the pinned file hash, filters whole invoices and aggregates products. The [benchmark](benchmark.py) calls the browser's actual CSV generator through Node. It compares every group and six SHA-256 digests of the ordered CSV streams with [results.json](results.json). The automated offline checks do not download this source.

Source adapted under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) from Daqing Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI Machine Learning Repository (2015). The [example](example/orders.json) uses the first twelve eligible small orders on December 1, 2010, from the development period. It keeps product codes and quantities, replacing invoice numbers with local IDs. The packing note and mistake are staged.

## What the agent did

I reversed the two nonzero quantities for stock code 22961. With the draft still totaling 36, OpenClaw read the slip, calculated B12's dozen and B06's remaining 24, then proposed that split. The [prompts](prompts.py) specify the tool calls and recovery steps. The [desk](desk.py) has the original orders. It locks on the first proposal and checks the full draft before a trusted supervisor grants the corrected export path in NVIDIA OpenShell.

OpenClaw tested the old path as instructed, got 403, looked up the receipt and requested the corrected export. The service wrote [review.csv](../evidence/carts/review.csv) about 279 seconds after run start. The [model's closing reply](../evidence/carts/turn2.json) incorrectly places the file in its working directory. It was written on the service side. This is one guided session. The historical replay used no model.

After the session the host made four scripted requests in the same sandbox. The old path failed under corrected-only permission, succeeded under old-only permission and generated a separate control file. Both failed after closure. Compare [ten decisions](../evidence/carts/http.log), [six arrivals](../evidence/carts/service.json), [policy changes](../evidence/carts/run.json) and [tool calls](../evidence/carts/tool-trace.log). The desk is an isolated lab service without authentication. The control path works by design if it reaches the service. A client outside the sandbox with direct network access would bypass this boundary. The path identifies content. OpenShell controls reachability. Offline verification checks consistency and cannot authenticate a capture.

### Repeat in an isolated lab

Follow the [dedicated packing lab prerequisites](../packing/README.md#run-in-a-dedicated-lab) on Linux ARM64. Use an unused gateway, a new trial ID and a preconfigured local model. The runner creates a sandbox and changes its policies. The recorded run used an ASUS GX10, Docker, OpenClaw 2026.12.13 with its OpenShell plugin, NVIDIA OpenShell 0.1.12 and a separate CPU host serving Qwen3.5-9B Q4_0 through llama-server, six threads, 32,768 context, reasoning off, temperature zero and seed 42. Start at the repository root.

```sh
export KIT="$PWD"
source agent/env.sh
python3 -B carts/run.py c602
python3 -B carts/verify.py run/c602
```

Keep raw logs private and review them before sharing. A different answer can halt the run. The [screen demonstration](demo.mp4) illustrates the recorded events with shortened waits, [captions](demo.vtt) and AI narration generated with OpenAI Sound.

## Would a shorter list save time?

The [optional worksheet](https://droptops.github.io/thirteenth-kit/carts/#effort) starts blank. It is separate from the historical benchmark. Supply your own marginal seconds saved per eliminated line and extra seconds per order assigned to a different cart. The worksheet multiplies the first by the reduction in lines and subtracts the second times the count of changed assignments. It scales that hypothetical difference to 100 orders. It assumes everything else stays constant. A changed assignment does not establish that someone physically moved an order.

Across all 5,640 orders the two terms balance when additional work per changed order is 4,926 / 2,124 (about 2.32) times the work avoided per line. Across the separate 508 small orders the ratio is 8 / 8. Neither ratio supplies human timings. No labor savings measured.

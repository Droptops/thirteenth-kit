# What counts as a better packing list?

Frozen before the September–November replay, December 23, 2026. The unit of work is one checkable stock-code line on a four-position pick list. One line can specify splits to several destinations on that cart. Count every line, including repeats. One occurrence per distinct product in each released group is unavoidable. Report extra occurrences separately.

## Source and split

[Daqing Chen, Online Retail (2015), UCI](https://doi.org/10.24432/C5BW33), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Reuse under the same attribution. This UK retailer mainly sold gifts and served wholesalers. We transform the [CSV](https://archive.ics.uci.edu/static/public/352/data.csv) into local order numbers and product quantities. No customer fields, free text or original invoice identifiers are in our derived examples. See [source.py](source.py) for the pinned hash and filters.

Use December 2010 through August 2011 for development, September through November 2011 for the final comparison. Omit incomplete December 2011. A six-digit invoice qualifies only if every line has the same timestamp, UK country, positive quantity and price, and a five-digit stock code with up to two uppercase suffix letters. Sum repeated lines within an order. No attempt to infer later refunds, shipments or actual pick paths.

Use **all** qualifying invoices for the main result. The positions identify orders. Large wholesale orders may require staging lanes or multiple containers. Also show a separate, overlapping cohort with a maximum of 24 units per order, regrouped before planning. That limit was added after seeing a development invoice with 74,215 units. It does not establish that products fit a bag.

## Paired comparison

Sort each date by invoice time then invoice number. Start from consecutive groups of twelve already released together. Use the same group and four order positions per cart for all methods. Do not cross dates or groups. Keep incomplete groups in arrival order in all arms. Count them in the totals.

1. Arrival order assigns the first four to cart one, next four to cart two and last four to cart three.
2. Greedy starts with the earliest remaining order and adds the order sharing the most distinct products with the cart. Break ties by original position.
3. Exact checks all 5,775 partitions into three groups of four and their cart assignments. Minimize the sum of distinct stock codes per cart. Break ties by fewest orders moved to another cart, then by original index sequence.

The production JavaScript must produce three actual CSVs per group. The separate Python auditor reconstructs the ordered bag IDs, product counts and quantities from each file. Stop on any mismatch, worse result than a baseline, or changed incomplete group. Report lines, distinct products per group, all bag/product placements, units, orders moved from the arrival cart and wins over each baseline.

For a negative control, move one unit on the first pick line of every eligible exact list to a different bag in the same cart. The total and product must stay identical. Require rejection specifically for incorrect bag quantities. This checks the auditor, separate from the OpenClaw demonstration and OpenShell permission checks.

## Limits

There are no shelf coordinates, tote volumes, release times, walking measurements or human participants. Batching could add sorting, waiting or checking work. Never infer minutes, physical touches, dispatches or cost savings from line counts. The historical retailer did not test the tool.

# Waiting for the release checks

I run [check.py](../check.py) before publishing changes to the kit. On this Windows 11 desktop with a Ryzen 7 7700 and Python 3.12.10, the median wait fell from **15.22 s to 6.05 s**. The difference between medians was **9.17 s per run**. All 12 measured runs passed.

The one-worker setting streams the original sequential loop. Four workers start the two long suites early and run independent subprocesses in parallel. Each suite reports its own results in the original order. The four-worker setting buffers output by command, so use `--jobs 1` for live diagnostics.

## Repeat the comparison

From the checkout root with Python 3.12, run

```sh
python -B evaluation/time_checks.py --pairs 1
python -B evaluation/time_checks.py --pairs 6
```

The first command warms the system and is excluded. The [timer](time_checks.py) measures elapsed wall time around the entire subprocess with captured output in both modes. It alternates which goes first, uses the same checkout, locks the 19 command labels from [the previous runner](https://github.com/Droptops/thirteenth-kit/blob/6c44ad747303c366ef55ceaef859477ecdfa54e5/check.py) and checks all six unit test counts (114 tests). A nonzero exit stops the comparison. In a separate throwaway copy, replacing the role bindings with an empty object made the previous runner and the new default each run all 19 commands, report the same two failures and exit 1.

## December 23, 2026

| Pair | First | 1 worker (s) | 4 workers (s) | Ratio |
|---|---|---:|---:|---:|
| 1 | 1 | 15.262 | 6.086 | 2.508× |
| 2 | 4 | 15.211 | 6.061 | 2.509× |
| 3 | 1 | 15.229 | 5.989 | 2.543× |
| 4 | 4 | 15.142 | 6.043 | 2.506× |
| 5 | 1 | 15.138 | 6.105 | 2.480× |
| 6 | 4 | 15.275 | 6.005 | 2.544× |

Median paired ratio **2.509×**. This is one machine with warm caches and six pairs. It measures only this local verification command. The other CI steps, OpenClaw, model time and volunteer work are outside the measurement. See the [shift import comparison](../intake/) for a separate measurement of data entry.

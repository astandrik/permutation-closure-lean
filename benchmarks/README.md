# Same Graph, Different Costs

Three sets of generators give exactly the same group, input graph and closure graph on eight points. Changing the last generator increases the number of attempted unions from 10 to 12 to 14. In each case seven unions merge distinct classes. This benchmark measures how those changes affect the time to construct the entire labelled edge set.

The [Lean specification](https://github.com/astandrik/permutation-closure-lean/blob/0f05d944f8a0837093a5b8edd244a15202a21f30/PermutationClosure.lean#L214) describes the mathematical output. The [four implementations](closure_graph.py) and the timing harness use Python's standard library. The recorded interpreter was CPython 3.12.14.

## Check the results

From the repository root, run `cd benchmarks`. If you extracted the companion ZIP, open its `permutation-closure-benchmark` directory. Run the following commands there.

```sh
python3 -B benchmark.py check
python3 -B tables.py
```

The first command compares the actual labelled edge sets. The second verifies the measured source files, checks every batch against the method schedule, recomputes session means and quartiles, and reproduces the tables, including the historical comparison. Each recorded run has 5,544 batches. To check the file hashes, use `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on GNU/Linux.

## Repeat the measurements

Use fresh output directories. Run the commands serially. If your system lacks `nice`, invoke Python directly.

```sh
nice -n 10 python3 -B benchmark.py run my-run1 --pass-number 1
nice -n 10 python3 -B benchmark.py run my-run2 --pass-number 2
python3 -B benchmark.py audit my-run1
python3 -B benchmark.py audit my-run2
```

The results in each new directory include `summary.json` and `sessions.csv`. The two schedules use different seeded shuffles and separate calibrations. The supplied `tables.py` reads `run1/` and `run2/`. For a new pair of runs, place directories with those names in a separate copy of the code and run `python3 -B tables.py --write` to generate the five derived exports.

## What the timer covers

Each generator is a tuple of images of the vertices, labelled from zero. For the generated subgroup H, the output is a fresh Python `frozenset` of all pairs (x, y) with x ≤ y for which some element of H maps x to y. Every vertex has a loop. A component of size s contributes s(s+1)/2 pairs.

| Key | Timed algorithm |
|---|---|
| `enum` | Enumerate the subgroup by breadth-first right multiplication from the identity. Project the permutations onto their image pairs. Inverses supply the opposite orientation. |
| `components` | Build adjacency sets, traverse them by depth-first search (DFS) and sort the vertices of each component. |
| `union_find` | Unite each nonfixed image with its source by size, using path halving. Gather vertices by root in increasing label order. |
| `orbits` | Follow generator images from each unseen point using a growing list as a queue, then sort each orbit. Every inverse of a finite permutation is a nonnegative power. |

The three point-based methods emit all pairs with repetition within each class. Each timed call includes construction from in-memory tuples, reading the size and releasing the result. Complete set comparisons run before and after each timed case. The runner also verifies the last count in each batch outside the timer. The `expected_edge_sha256` column identifies the reference edge set. Hashing, warm-up and explicit pre-batch garbage collection run outside the clocks. Cyclic GC is enabled inside them.

## Inputs and controls

- The four methods agree on 409 inputs. These include all 72 generator sets on zero through three points, 301 sets of at most two generators on four points, 24 seeded inputs and twelve timed fixtures. On the 393 inputs generating groups of order at most 24, an untimed check iterates all pairwise products from the generators and identity to the first unchanged round. It checks every group element and edge.
- For n = 4, 6, 8 the full cycle is paired with its inverse or with a transposition. The identity supplies the loops. Each pair fixes both graphs and changes the subgroup order. Two further eight-point inputs rotate blocks of four jointly or independently.
- For the controlled S8 triple, the ordered generators are the identity, the cycle (0 1 … 7) and the product of the first j disjoint swaps from (0 1), (2 3), (4 5), for j = 1, 2, 3. Enumeration confirms 40,320 distinct elements in every case. The cycle has already connected all points when the last generator is read. Each additional swap gives two more redundant union attempts along an existing edge.
- On 32, 128, 512 and 4,096 points the same three generators act identically on each octet. The same word acts on every copy, so restriction to the first octet is faithful and the group still has order 40,320. These cases produce 9n/2 edges. The single-orbit inputs at n = 32, 128, 512 replace the separate cycles by one n-cycle while retaining the first swap in every octet. These produce n(n+1)/2 edges. The three point-based methods agree with the explicit cliques of the known partition on all 15 larger inputs.

## The primary comparison

In each session let G(j) be the time for union–find minus the time for DFS. The primary comparison on S8 is Δ = G(3) − G(1). Subtract within the session before taking the median. At eight points Δ was positive in all 24 sessions. The gap grew at both intermediate steps in 10 of 12 sessions in Run 1 and 8 of 12 in Run 2. Changing the generator also changes memory access and branching, so this measures the combined effect of that input change.

Both runs used one Apple M5 Max, macOS 26.6.2, on AC power with Automatic selected. Run 1 spanned 11:00:36–11:02:53 and Run 2 spanned 11:02:56–11:05:16 Moscow time on 12 December 2026. All 48 session boundary samples reported AC power and active mode 0. The one-minute load averages at those boundaries were 5.46–7.08 in Run 1 and 6.53–6.96 in Run 2 on 18 logical CPUs. These are descriptive measurements on one shared host.

Each run used twelve fresh Python interpreters in series at niceness 10. Run 2 started from a clean unpacking of the frozen sources. Sessions shuffled all 27 fixtures. Each four-method fixture used four orders per session with every method occupying every position once. Each of the 24 orders occurred twice across the run. For each three-method fixture, all six orders occurred in every session.

Batch sizes target 20 ms per method and fixture, with at least one call. Divide each batch duration by its call count, average within a session and then take the median across twelve sessions for each run. Ratios divide two means within the same session. Quartiles use linear interpolation with inclusive endpoints. The experimental unit for these summaries is the session. The source digests and primary comparison were recorded locally before timing.

## Files and prior work

| Files | Contents |
|---|---|
| [closure_graph.py](closure_graph.py), [design.py](design.py), [benchmark.py](benchmark.py), [inputs.json](inputs.json) | Algorithms, fixtures, method schedules and runner |
| [protocol.json](protocol.json) | Frozen design, source digests, timestamp and planned comparisons |
| [run1](run1/), [run2](run2/) | Calibration counts, edge checks, raw observations, session means, summaries and environment |
| [tables.py](tables.py), [times.csv](times.csv), [ac-comparison.csv](ac-comparison.csv) | Replay, elapsed and CPU times, and both runs side by side |
| [controlled-gaps.csv](controlled-gaps.csv) | The three levels, paired changes, quartiles and session counts |
| [timed-inputs.json](timed-inputs.json) | Explicit permutations and reference partitions for all 27 timing fixtures |
| [s8-ratios.csv](s8-ratios.csv), [historical/two-method.zip](historical/two-method.zip) | Paired S8 ratios and raw evidence for the earlier two-method comparison |

The historical ratio in Table 2 uses the earlier study's eight sessions. Its median full enumeration time divided by DFS time was 22,295.67, rounded to 22,300. The four-method rows use the two new runs. All methods construct the same 36 edges on this fixture. Full enumeration also constructs all 40,320 group elements.

The underlying graph identity appears in the [2016 appendix](https://www.economics-sociology.eu/files/ES_9_2_Shvedovsky_Standrik_Bilan.pdf#page=10). Direct traversal follows [Hulpke, Algorithm I.4](https://www.math.colostate.edu/~hulpke/lectures/m676cgt/hulpkenotes.pdf#page=13), with a related implementation in [SymPy](https://github.com/sympy/sympy/blob/sympy-1.14.0/sympy/combinatorics/perm_groups.py#L5072). [Kirkpatrick, p. 74](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2011/Archive/EECS-2011-25.pdf#page=91) uses union–find on generator images. [Lee, §4.2](https://www.mdpi.com/2220-9964/14/5/198) compares DFS and union–find on mesh connectivity. The present comparison holds the subgroup and both labelled graphs fixed and measures the time to emit the full closure edge set.

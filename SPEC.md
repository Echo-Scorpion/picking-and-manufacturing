# One aisle, three picking policies

**Question.** Does less walking still win after sorting and independent checking? Use the same work for all policies. This is a deterministic simulation of one worker. Keep measured trial results separate.

## Input

Read `input.json`. Each order has a unique text `id`, its `picks_m` list of nonnegative integer distances down a single straight aisle and a `due_s` handoff deadline. All orders are ready at time zero and stay in input order. Every position in the list is one pick. Repeated coordinates still cost pick time. The packing bench is at zero.

`seconds_per_m` is a positive integer. `pick_s`, `check_s`, `tote_drop_s` and `bench_sort_s` are nonnegative integer seconds. `totes` is the positive number of separate orders a cluster cart can hold. Use at least one order and one pick per order. Reject conflicting order IDs with `status = invalid`, `code = duplicate_order` and `id`.

## How to calculate a trip

1. Start at the bench. Walk to the farthest required position and back once. The trip distance is twice that position. Travel time is distance times seconds per meter. Every group starts after all checks on the preceding group finish.
2. Pay `pick_s` for each list entry, including two items at the same stop. Add the policy's handling cost below.
3. Complete all walking, handling and sorting for this group before starting final checks. Check each order in input order at `check_s` per order. Record its finish at the end of its own check. An order exactly on its deadline is on time.

| Policy | Which orders travel together | Added cost per pick |
| --- | --- | --- |
| `individual` | One order per round trip | Zero |
| `cluster` | Consecutive groups of up to `totes` orders, including the last partial group | `tote_drop_s` while placing each item in its order tote |
| `batch` | All orders in one combined trip with sufficient bulk capacity for this experiment | `bench_sort_s` on return to the bench |

Return `status = simulated` and a `methods` object keyed by the three policy names. For each return total `walk_m`, cumulative `finish_s` in input order, final `elapsed_s`, and `late` as the ordered list of late IDs. Return all policies tying for minimum elapsed time in `fastest` in the table order. The quickest completion can still delay urgent kits.

## Reference calculation

For the eight-order example the individual trip maxima are 8, 6, 9, 10, 8, 4, 9 and 10 meters. Their 128 meters plus 16 picks at 2 seconds and 8 checks at 2 seconds produce 176 seconds. Four totes require two trips of 20 meters, giving 120 seconds after handling. One bulk trip takes 100 seconds, but the first order finishes at 86 seconds against a 30-second deadline. Raising the sort cost to 8 seconds per pick makes the bulk trip take 196 seconds.

A good explanation shows elapsed time and the orders that become late. Keep the stock layout fixed. To test whether random locations help, run a different experiment changing only the layout while preserving the orders and method.

## Next measurement

Collect elapsed time through the last verified kit. Include replenishment, mispicks, corrections, handoffs and waiting at the constrained station when observed. Record walking distance and labor time separately if a second employee sorts. The simple model has no congestion, routing conflicts, fatigue, shift breaks, due-date optimization or evidence of a real productivity gain.

## Command-line contract and verification

Read the single directory argument in [the adapter command](README.md#single-aisle-contract). It may be an absolute path containing spaces. Use only the files in that directory. Preserve the inputs. The directory name has no domain meaning. Emit exactly one UTF-8 JSON object on stdout. Send human diagnostics to stderr. Expected business findings and documented invalid packets produce their specified JSON with exit code zero. Unknown file, shape or runtime failures outside this profile should return a nonzero exit and a useful diagnostic.

`python verify.py` checks readability, including paired files, CSV shape and duplicate JSON keys. `python verify.py --run python app.py` runs the implementation separately on fresh copies of all 6 input sets. Object key order is immaterial. Field presence, values, JSON types and array order must agree. The harness checks input preservation. The 30-second per-example allowance applies only to this tiny acceptance suite.

To check the deadline boundary, move a due time to exactly the computed handoff and then one second earlier. Verify that only the late flag changes. Also test two orders sharing the most distant bin.

The [examples](examples/) and [expected answers](expected/) cover selected cases. Document the assumptions behind any extension.

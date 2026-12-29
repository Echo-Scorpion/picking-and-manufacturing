# Scenario and API reference

A `warehouse.v1` scenario is a snapshot. Every time in a simulation is a modeled integer second relative to a common zero. Use meters for path lengths, milliliters for volume, grams for mass and whole base units for material. Means can be fractional. The simulator does not infer a shift, a conversion rate, a manufacturing schedule or an inventory receipt from a route.

## Minimal study

```json
{
  "schema": "warehouse.v1",
  "revision": "trial-1",
  "name": "Two kits",
  "rates": {
    "seconds_per_m": 1, "pick_s": 2, "check_s": 2,
    "bench_sort_s": 2, "tote_drop_s": 2, "totes": 2
  },
  "orders": [
    {"id": "X", "due_s": 24, "lines": [{"sku": "A", "qty": 1}]},
    {"id": "Y", "due_s": 26, "lines": [{"sku": "B", "qty": 1}]}
  ],
  "layouts": {
    "Current": {"locations": {"A": 7, "B": 7}},
    "Near": {"locations": {"A": 6, "B": 6}}
  },
  "centers": {"Line 1": {"opens_s": 20, "cycle_s": 10}}
}
```

Cluster on **Current** walks 14 m once, handles two lines for eight seconds, then checks X and Y. Handoffs at 24 and 26 meet both deadlines. X causes four seconds of material starvation. Y then waits eight seconds. Set X's deadline to 23 and only its lateness changes. Repeated coordinates do not merge picks.

The application accepts UTF-8 JSON and rejects duplicate keys, unknown scenario fields, fractional physical inputs and ambiguous IDs. In the browser use **Import** for a standalone scenario or saved study. In **Full JSON** edit an object containing `scenario` and a two-element `plans` array. The interactive limits are 1,000 jobs per scenario, 80 for disruption sweeps, 100 for rate sweeps, and a 2 MB HTTP request. Use the Python API for large offline comparisons. Browser integer inputs and results, including converted quantities, must stay within ±9,007,199,254,740,991 for exact representation. Downstream callers should retain the original bytes and the revision of any external snapshot.

## Headless calls

```python
from warehouse_sim import (
    Individual, Cluster, ProtectEarlyOrders, compare_scenarios,
    from_packet, run_scenario, search_groups, sensitivity, stress,
)
from warehouse_sim.catalog import sample
from warehouse_sim.study import pair

scenario = sample("eight")
policy = ProtectEarlyOrders(count=2, then_group=2)
r = run_scenario(scenario, policy, layout="Near slot",
                 disruption={"trip": 3, "delay_s": 2})
assert r["labor_s"] == 154 and not r["late"]
assert r["jobs"][2]["handoff_s"] == 76

same_wave = compare_scenarios(
    scenario, baseline="Current", candidate="Near slot",
    policies=[Individual(), Cluster(2), policy],
    disruptions=[None, {"trip": 1, "delay_s": 2}],
)
assert len(same_wave["runs"]) == 12

plans = [
    {"layout": "Current", "policy": "individual"},
    {"layout": "Near slot", "policy": {"kind": "protected", "protect": 2, "max_orders": 2}}
]
two = pair(scenario, plans)
assert [r["labor_s"] for r in two["runs"]] == [176, 152]
assert stress(scenario, policy, layout="Near slot")["max_late"] == 0
assert search_groups(scenario, layout="Near slot")["best"]["groups"] == [1, 1, 2, 2, 2]
assert sensitivity(scenario, variable="cycle_s", values=[17, 18])["rows"][0]["leaders"]["starvation_s"] == ["cluster"]
```

- `compare_scenarios(demand, baseline, candidate, policies, schedule, disruptions)` accepts a legacy packet or scenario. Layouts may be existing names or inline layout definitions. The optional schedule replaces the centers for all runs. Results iterate layout, then policy, then disruption. Without selected layouts, the function uses every layout. Without selected policies, it uses the three original methods.
- `pair(scenario, plans)` compares exactly the chosen pair. `replay(study)` ignores stored results. The study envelope has `schema: warehouse.study.v1`, `basis: modeled`, `scenario`, `plans` and optional `result`. The planner can omit large output on export. A `warehouse.comparison.v1` reply contains a fingerprint of the shared scenario and the list of `warehouse.result.v1` runs. The fingerprint is a reproducibility aid. It does not authenticate a caller.
- `from_packet(packet, cycle_s=20, opens_s=30)` gives every list entry a distinct item ID such as `J1.2`. Positions alone cannot establish that items share stock. Omitting `cycle_s` makes machine metrics unknown.
- The original `compare` and `simulate` still use [SPEC.md](../SPEC.md). They return no planning fields. The documented duplicate ID finding is a business result. Other invalid cases raise `InputError` or `ValueError`, and command-line adapters send a diagnostic to stderr with exit code 2.

## Demand and handling

`schema`, `revision`, `name`, `rates`, `orders` and `layouts` are required. Keep the revision stable only for the same source snapshot. Optional `note` and `origin` are descriptive. Convert calendars to common elapsed offsets externally. The engine does no time-zone, DST or civil-date arithmetic.

| Input | Rule |
| --- | --- |
| `rates` | All six fields from the minimal study. Walk seconds per meter and totes are positive. Other costs allow zero. A zero-second check or recheck needs a staffed instant and records a verification milestone even though it charges no labor. |
| `orders` | Nonempty list. Each order has a unique printable `id`, signed integer `due_s` and a nonempty `lines` list. Equality at the handoff deadline is on time. |
| `lines` | Each row has `sku` and positive `qty`. A row is one physical pick action even if the count is greater than one. Repeat rows for separate actions. Include per-unit `weight_g`, `volume_ml` and `family` when relevant to cart rules. |
| `release_s`, `priority` | Default 0. Higher priority is more urgent. A positive priority counts as rush work. A picker already on a route finishes it before reassignment. |
| `delivery_s` | Per-order transfer after checking, default 0. The worker cannot work elsewhere during delivery. |
| `correction_s` | Optional corrective labor after a failed first check. The field's presence, including zero, forces another final check. |
| `repick` | Optional list of distinct, already demanded SKUs. Retrieve all their missing lines on another tour from the bench. Use the locations at the next staffed departure, including a move during a shift break. The claim remains issued once. This models retrieval of missing units. Destroyed units need a separate stock adjustment. |
| `cancel_s` | A cancellation at or before dispatch prevents picking. If it occurs by handoff the in-flight work remains charged and issued stock requires reconciliation. A check completed strictly before cancellation remains in the history. The canceled kit has no delivery or machine start. A cancellation after handoff does not retroactively undo an accepted kit. |
| `pickers` and `sorters` | 1–32 pickers, 0–32 dedicated sorters. Default one picker, no separate sorter. Sorters serve returned trips in return-time order, doing sort, checks, corrections and delivery. A sorter frees the picker for the next trip at return. |
| `cart` | Optional positive `max_orders`, `max_picks` (lines), `weight_g`, `volume_ml` and `incompatible` family pairs. A single impossible job is rejected. A variable group stops before it exceeds any limit. A fixed group must fit in full. |
| `supply` | Optional explicit ledger. With no ledger, availability is assumed for simulation only. See [material evidence](evidence.md). |

## Picking strategies

Pass a policy name or an object with `kind` and optional fields. Default dispatch is FIFO among released, materially eligible jobs. Input order breaks ties. A later job can proceed when an earlier job lacks material.

| Strategy | Example | Rule |
| --- | --- | --- |
| Individual | `{"kind":"individual"}` | One job per trip, no extra placement or sort charge. |
| Cluster | `{"kind":"cluster","max_orders":2}` | Up to the smaller of the specified width and cart totes. Pay placement per line even for a final singleton. |
| Batch | `{"kind":"batch"}` | All eligible work up to any explicit order and safety limits. Pay sort time for every line after the return and before the first check. |
| Protected | `{"kind":"protected","protect":2,"max_orders":2}` | Initial individual departures, then cluster trips. The name `"protected"` and omitted fields default to two singles followed by pairs in the API, CLI and planner. |
| Fixed groups | `{"kind":"groups","groups":[1,1,2,2,2]}` | Consecutive input groups. Wait for the entire group. A width of one uses individual handling. Widths must cover all jobs exactly once. No cancellations or reordering. |

For example, `run_scenario(sample("eight"), "protected", layout="Near slot")` gives the same five trips as `ProtectEarlyOrders(2, 2)`. Set `protect` to zero to start grouping immediately. An explicit `max_orders: null` uses all available totes subject to the cart limits, as does clearing **Group limit** in the editor. On the command line, `--protect 0 --width 4` allows four per trip from the start.

Set `dispatch` to `due` or `priority` to rank eligible work by earliest deadline or by priority then deadline. Priority dispatch sends an urgent first job alone. `reserve_rush: true` keeps the last picker available for urgent jobs with two or more pickers. Assignments occur at safe departure boundaries. There is no mid-aisle abandonment.

A disruption is `{"trip":1,"delay_s":2}`, one-based in dispatch order. The charged delay is between finishing travel and becoming available to the bench. The trip's `returned_s` includes this delay. With multiple workers it may change later dispatches. `stress` runs the undelayed case and a fresh replay for every original departure.

`search_groups` considers up to 256 consecutive groupings by default, with a hard maximum of 4,096 on at most 20 jobs and one picker. This search uses simple routing and fixed group order. It requires a known schedule, all deadlines met and starvation within the chosen cap in every replay. It minimizes worst labor, worst starvation, distance and group tuple in that order. A result with `exhaustive: false` is limited to the screened prefix. A group that cannot fit a shift, find a continuous aisle window or complete a correction is excluded and the search continues. Invalid shared inputs still raise an error.

## Floor and storage

All layouts map every demanded SKU to a `locations` entry. One coordinate can represent multiple bins and multiple picks. For a straight aisle use nonnegative integer meters from the bench. Otherwise give each location a node ID and supply a `network`. See [the two-aisle fixture](../warehouse_sim/samples/crossing.json).

- A network needs a `depot`, a map of `nodes` with two integer display coordinates each, and a list of `edges`. Use `["from","to",metres]` for both ways or add `"one_way"` after the positive distance. Remove an edge to block a path. The engine uses declared distances. Coordinates only draw the graph. Every required stop must be reachable from and back to the depot.
- `route: "simple"` orders stops by nearest remaining shortest-path distance. `"exact"` solves up to ten required stops using dynamic programming. `"ortools"` uses the optional dependency for up to 150 stops. `budget_ms` bounds each routing solve from 1 to 5,000 milliseconds. Startup, graph construction and replay are outside that solver limit. An unavailable, oversized, worse or timed-out solution falls back to the legal nearest tour. The trip records the solver, status, traversed edges, pick counts and effective sequence. Solver timing can change which feasible solution is returned.
- `exclusive_aisles: true` reserves each physical edge for one traversal at a time in either direction. Straight aisles are split at all known locations, including future destinations. The dispatcher reserves the earliest available traversal in trip-planning order. Workers can wait on staffed time or pause off shift. This is a deterministic reservation policy. It does not model node occupancy, acceleration, overtaking, collision risk or priority preemption.
- `storage` defaults to `dedicated`. `abc` places frequently requested lines closer to the bench, using round-trip path distance on a graph. `random` shuffles existing valid locations with the integer `seed`. `pools` maps SKUs to compatible storage populations. A reproducible seed identifies one realization. Use multiple matched seeds to study variability.
- Optional `bins` explicitly constrains each address with `location`, positive `slots` (default one), `pool` (default common) and `closed`. Each stored SKU occupies one slot. This is a count of SKU assignments, independent of quantities and cart weight. Without bins, vacancy is unverified. Reported free and closed slots are unknown.
- Scheduled `moves` list `sku`, `at_s`, `labor_s` and `location`. In `chaotic` storage a missing destination chooses a seeded vacant, open and compatible slot. This strategy needs `bins`. A move is a supplied completion event using separate labor. The assigned location changes immediately at its timestamp. A trip gets its planned locations at departure. A missing SKU at the end of handling triggers a corrective route and another check. A second change during that corrective attempt requires replanning. See [the moved-item case](../warehouse_sim/samples/recovery.json).
- `move_labor_s` is fixed relocation labor charged once per wave. The result also charges moves completed by the end of picking work. Later moves are marked pending. Current operations and proposed one-time changes can therefore be priced separately. A move is not a stock receipt or a quantity adjustment.

## Production and clocks

All staffed windows are sorted pairs `[open, close)`, including the opening instant and excluding the closing instant. Adjacent windows are continuous. Omission gives an always-staffed resource. Empty windows mean no availability. `picker_windows` and `sorter_windows` apply to their respective teams. Labor can resume across shifts. A pick or verification needs a staffed instant even at zero cost. Shared-edge travel requires one continuous staffed interval. An unschedulable worker action yields a diagnostic.

`centers` maps names to machine definitions. Orders use `center` (default `Line 1`) with optional `alternates` and `requires` predecessor order IDs. A machine's earliest candidate is restricted by `opens_s`, `windows`, previous jobs, release and completed prerequisites. `cycle_s` is positive. A job can override it with positive `process_s` and add `setup_s`. Machine setup is included in occupation, separate from picker labor. To forbid splitting setup and work across gaps set `continuous: true`.

The default `sequence` is `fixed` input order. `ready` takes the earliest feasible start, breaking ties by input order. `priority` prefers a higher priority among simultaneously feasible candidates. An alternate center can win only one placement for the job. Contradictory production dependencies and insufficient machine windows leave the affected jobs unscheduled. Aggregate starvation, average queue and final completion then remain unknown.

A machine can have an ordered list of nonoverlapping `interruptions`. Each has `start_s`, `end_s` and `kind` equal to `maintenance`, `failed` or `blocked`. The engine removes these spans from staffing once. `unavailable_s` breaks out the affected staffed time through that center's last job.

```text
Eligible time = earliest staffed start allowed by release, predecessors and machine
Starvation    = staffed time from eligibility until the checked kit arrives, if later
Kit queue     = actual machine start minus handoff
Last job end  = latest finish after processing, setup and any calendar pauses
Labor         = picker time + bench time + relocation + replenishment
```

Starvation sums lost machine-seconds over centers, which can exceed clock time. Calendar closures, waiting for a predecessor and idle time after the last job are excluded. When jobs can be resequenced, attribution follows the job selected by the scheduling rule. Inspect `production[].gaps` for exact intervals, `production[].spans` for occupied intervals and `staffed_idle` for per-center material delay. No schedule means `schedule_status: unknown`. Zero is reserved for a measured model outcome.

Picker labor includes active work, route contention and an explicit disruption. It excludes time before first dispatch or between jobs with no eligible work. Sorter labor includes work on the bench, corrections and delivery. Machine processing is reported separately. `elapsed_s` runs from time zero through the last required checked handoff. Manufacturing can continue later.

## Extension and solver boundaries

The result also gives total separate-sorter wait in `bench_wait_s`, the sum of return-to-service delays over trips with a dedicated bench. This is clock time and excludes labor. Divide the number of successfully delivered, noncanceled kits by total person-hours for `correct_per_labor_hour`. An incomplete replay, empty demand after cancellations or zero labor makes that rate unknown.

For interactive OR-Tools requests, an isolated local worker has an additional eight-second response limit including library imports. A timeout stops that worker and triggers a fresh feasible replay with ordinary routing and the original machine sequence. Selected disruptions still apply. The response explains the fallback. The Python API reuses the native modules in process and applies the individual solver budget directly.

Keep new plan selection separate from time, material and capacity accounting.

1. For an external policy, generate `{"kind":"groups","groups":[...]}` or a candidate policy using the supported dispatch and routing options. Replay it with `run_scenario`. Reject incomplete results before ranking them.
2. A layout generator can supply a copied `locations` map with valid bins, graph edges and move events. A supply strategy can propose transfer requests against existing cleared back stock. The ledger checks availability before transfer.
3. Inside the package, `policies.formation` and `rank` choose groups and order. `network.Network.tour` chooses routes. `storage.Storage`, `supply.Ledger` and `production.production` handle locations, quantities and the machine schedule. Keep inventory changes and timing arithmetic out of policies. New behaviors need independent expected decisions and tests across the packet and scenario interfaces.
4. `warehouse_sim.optimization.sequence` optionally uses CP-SAT to minimize last completion on at most 200 jobs, with one solver worker, explicit prerequisites, alternate centers, nonoverlap and continuous windows. It assumes the planner may change input order. It replays the selected order and retains the feasible baseline if the solver cannot improve or match it. Its input must already have a complete feasible schedule. The optional SimPy queue adapter is an independent check of the fixed single-machine queue only.

The planner evaluates alternatives. It does not dispatch equipment, reserve operational inventory, validate physical safety or guarantee an optimal floor.

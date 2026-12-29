# Material evidence and reported trials

Simulation, reported handoffs and paired timing observations answer separate questions. The simulator has no ERP client. Supply a de-identified local snapshot only when authorized. Do not put personal or operational records in a distribution.

## Read-only material scenario

Use `python -m warehouse_sim show stock` for the [held-stock example](../warehouse_sim/samples/stock.json) and `python -m warehouse_sim show refill` for the [replenishment case](../warehouse_sim/samples/refill.json). All scenario clocks are offsets in modeled seconds.

| Milestone | What it establishes | What still has to happen |
| --- | --- | --- |
| Promise or arrival | A supplier expectation or a physical opportunity | Record receipt under the receiving calendar |
| Received | A known quantity exists in a specific lot | Release held units after inspection |
| Cleared | A quantity is available at the pick face or in back stock | Replenish if needed and honor other claims |
| Allocated | A complete kit has an eligible claim | Collect, sort, correct, verify and deliver |
| Checked and delivered | Material is at the specified center, according to the selected evidence basis | Resolve processing prerequisites and machine availability |
| Processing | A staffed machine has started the job in the model | Finish the required setup and processing time |

The fictional job K needs 16 pieces. Two cartons of 12 arrive and are received. Eighteen pass inspection and three are reserved elsewhere. Only 15 pieces are available to K. One more clears and is reserved with the others at 300. Travel, picking and final checking cost 30 seconds. With the machine staffed from zero, the earliest modeled handoff is 330 and all 330 seconds are starvation. With windows `[[0,10],[300,400]]` the same handoff causes 40 staffed seconds of starvation. If only a promise replaces the missing clearance, a kit cannot be confirmed. An overdrawn reservation is invalid input.

In the planner, choose **Held stock → Inspect**. The material section gives the balances at release, before any job dispatches at that instant. A cleared piece can still sit in back stock, travel with a replenisher or belong to another job. Only free pick-face units and this job's own matching reservation count as eligible. Several jobs can see the same free stock at release. The allocation step consumes each unit at most once.

For a caller, each modeled job with explicit supply has a `material_flow` entry per demanded SKU, combining any repeated lines. The `at_release` object gives gross receipts, holds, previously issued and returned quantities and the cleared balance still on hand. That cleared balance comprises free units, matching reservations, other reservations, back stock and transfers in transit. The separate `allocated`, `checked` and `delivered` counts follow this job. `usable_at_start` gives the quantity only at a modeled machine start, after prerequisites, working windows and delivery all permit processing. It is null when no start is established. Use the job's `dispatch_s`, `checked_s`, `handoff_s` and `start_s` for the matching times. Without an inventory ledger, or if canceled before release, `material_flow` is null.

### Supply contract

To pin the calendar, quantity definitions and other source data, optionally add `source_versions` to the scenario. For example, `{"calendar":{"revision":"holiday-1","known_s":10},"quantities":{"revision":"box-2","known_s":0}}` records two immutable inputs. In the proof, echo `"source_versions":{"calendar":"holiday-1","quantities":"box-2"}`. Every revision must match. A revision recorded after the applicable cutoff is rejected. The caller selects the effective local schedule, converts it to elapsed windows and retains the original time zone and offset rules. No supporting project is required at runtime.

For example, take Friday at 15:30 as zero on a fictional week without an offset change. If receiving is closed through Monday, a Tuesday opening at 08:00 is 318,600 seconds later. A supplier can meet the Friday promise while the job still cannot pick. Receipt on Tuesday is a separate event. With clearance after 60 more seconds and 30 seconds of modeled work the handoff is at 318,690. Changing a later holiday calendar must not rewrite an earlier report.

`supply.events` is an array. Each event has a unique printable `id`, `kind`, `sku`, `lot`, positive integer `qty` and nonnegative `at_s`. Default `unit` is `each`. Exact authorized conversions use `pack_sizes` such as `{"Clip":{"box":12}}`. A unit from another SKU is not interchangeable. The model never rounds to a whole package silently.

Optional `known_s` defaults to the event time. An event is usable no earlier than both its actual and recorded times. A supplied `as_of_s` excludes later facts. Exact retries of an event ID count once. Conflicting retries are rejected. At the same instant, a completed replenishment lands first, then the following event kinds in order, then dispatch. Equal-kind ties use the event ID. A caller must resolve conflicting timestamps before building a snapshot.

When a visible event was recorded late, the replay checks the same issue against both physical event order and posting order. An inspection before receipt is invalid even if the inspection was entered later. An item already on hold, returned or reserved elsewhere at dispatch cannot be picked. A reservation already released cannot support a handoff. Until the delayed debit is posted, the replay withholds those units from the applicable lot and claim. A replacement must itself be physically available and recorded. The release breakdown shows any such `withheld` amount separately.

For example, a reservation released at 1 and reported at 9 cannot support a check against an allocation at 5. A new reservation at 7 cannot change that decision. The cutoff matters. A historical snapshot taken before a correction was known excludes that correction. Keep the original snapshot and explicitly replay newer evidence for reconciliation.

| Kind | Ledger effect |
| --- | --- |
| `arrival`, `promise` | Report an opportunity and next receiving opening. No inventory increase. |
| `receive` | Add held quantity within `receiving_windows`. |
| `clear` | Move held material to free pick-face stock. With `to: "reserve"` it goes to back stock instead. Must occur in `inspection_windows`. |
| `release` | Return an existing named reservation to free stock. |
| `reserve` | Move free units to the named `owner`. Both reservation operations support `revision`, defaulting to the scenario revision. Release stale reservations explicitly before reusing an owner. |
| `hold`, `return` | Remove free units from eligibility into inspection hold or supplier return. |
| `replenish` | Take cleared back stock into transit and schedule one replenisher for `duration_s` of staffed work, including travel and handling. A completion adds pick-face stock. |

An order can specify `revision`. Reserved material from another job or revision cannot satisfy that demand. A simulation uses matching reservations first, then free material, with stable lot order. It reserves a trip atomically only if all jobs fit. A released job blocked by supply remains pending. An eligible later job can dispatch. Canceled in-transit units remain issued until reconciled. A correction retrieves the already issued quantity without another claim. No negative balance is permitted.

For each lot, received units must equal held + free + cleared back stock + transit + reservations + issued + returned. The replay records service, replenishment spans, excluded IDs, duplicates and lot balances. An order's `stock_waits` shows initial shortfalls for each wait. `stock_ready_s` is the latest uninterrupted availability start before dispatch. Missing availability produces an unresolved wait. `material_wait_s` is conditional on having a supply ledger. A replenisher is a separate worker using `replenisher_windows`. A request charges its complete transfer labor even if another source satisfies a job sooner.

### Handoff proof

```powershell
python -m warehouse_sim audit stock handoffs
```

The independent [fictional evidence file](../warehouse_sim/samples/handoffs.json) uses `warehouse.handoffs.v1`. It gives the source `revision`, `as_of_s` and an array of `confirmations`. Each carries its own event `id` and order ID, order revision, center, allocated, checked, delivered and known seconds, a boolean `passed` and exact `lots` entries with SKU, lot and quantity.

This is an assertion about a reported material delivery, separate from the simulated result. The checker requires one unambiguous passed handoff with matching lot reservations. The dispatch revision and actual destination must agree, delivery must follow checking and precede effective cancellation, and all facts must be known by the cutoff. An identical retry is idempotent. A missing confirmation leaves a job unconfirmed. Impossible balances, conflicting IDs and stale snapshot revisions reject the request. Modeled replenishment is not admissible as a recorded completion. Supply an actual pick-face release for a review.

Use `review_handoffs(case, evidence)` for this boundary. A `confirmed` job means the supplied records support material delivery at the named station. The response includes `allocated_s`, `checked_s`, `delivered_s` and the verified `lots`. No machine state, future production start or ERP transaction is confirmed. A caller remains responsible for record authenticity, attaching the correct snapshot, calendar version, revision and conversion authority. A simulator export can never authorize production.

For example, if a job needs 16 pieces and has 16 reserved in lot A plus eight in lot B, the model would pick 16 from A. A reported handoff of eight from each lot is equally supportable. The reviewer aggregates repeated scans per SKU and lot, verifies the exact per-SKU demand and debits only the scanned units in its local replay. A scan of seven from A and nine from B fails even with spare stock in A. A failed proof consumes nothing.

## Paired observations

Use the **Evidence** tab or generate a blank header.

```powershell
python -m warehouse_sim template
python -m warehouse_sim template --events
python -m warehouse_sim trials local-data/paired.csv
```

Use UTF-8 CSV with the original header. The application accepts both the compact block summary and an interval timing sheet. Both return `basis: reported` and are kept separate from `basis: modeled` studies. The sample handoff is fictional. No observed trial data is bundled. Keep raw records and mappings private.

### Plan a fair block

Choose a frozen workload, common staffing and clock origin. Match the demand and deadline mix, shift, order-release conditions and operator experience within each block. Use a coded block ID. Record one `current` and one `candidate` run. Set `sequence` to 1 or 2 according to actual order. Alternate AB/BA or randomize beforehand. Preserve losing runs, corrections, breaks and shortages. Repeat enough independent blocks to estimate variation before planning a larger trial.

Use correct kits per labor-hour as the leading measure. Inspect urgent misses, failures, corrections and constrained-machine waiting before accepting a labor reduction. The report gives both raw runs and paired changes, sample count, order balance, range, mean, median and sample standard deviation. A single pair cannot estimate between-block variation. These descriptive statistics are insufficient for a causal productivity claim.

### Compact block CSV

Use the exact column names from `template`. Provide positive `kits`, time through the first and last successful checks, elapsed time through the last handoff, person-seconds in nonoverlapping pick, sort and other labor categories, walking meters, late and urgent-late kits, material starvation, mispicks and corrections. Count all corrected picks and rechecks, including work performed by additional employees. Machine wait is separate. Record completion through the real handoff even if it follows checking.

### Interval CSV

The header is `block,method,sequence,workload,job,trip,resource,task,start_s,end_s,value,urgent`. Use nonnegative whole seconds from the first release, anonymous worker or machine aliases and one row per actual interval. Give each job a trip ID for that run. The same demand and releases must match across the two methods even when trip grouping differs.

| Task | Required details |
| --- | --- |
| `release` | One per job. Start equals end. Put the deadline in `value` and 0 or 1 in `urgent`. Use a placeholder resource such as `-`. |
| `travel` | One employee's movement. Put meters in `value`. The first departure and final return of a trip are the outer travel boundaries. |
| `pick`, `place` | Identify the job for each item-handling interval. At least one pick per job. |
| `sort`, `wait`, `replenish`, `other` | Employee time attributed to a trip. Shared tasks can omit the job. Use `wait` for charged worker waiting only. |
| `failed_check`, `correct` | Each failed check needs a corrective interval for that job before rechecking. Include all corrective travel and retrieval labor under `correct`. |
| `check`, `deliver` | One successful final check per job after the trip's collection and sorting, then one delivery. Include zero-length delivery if simultaneous. |
| `starved`, `unavailable`, `processing` | Machine intervals. Attribute material waits to a released job only between release and delivery while the station can otherwise run. Record off-shift or failure time separately. Processing cannot start before delivery. |

Leave unused value and urgency cells blank. Distinct workers can overlap. A single resource cannot double-count an interval. The interval log ends for employees at the last delivery. The report derives labor per employee, task durations and aggregate trial measures. A missing event cannot be reconstructed from the simulation. Validate that the sheet covers the full observation window before interpreting a zero.

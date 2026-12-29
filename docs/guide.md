# Planner walkthrough

The planner makes no changes to orders or equipment. Its numbers describe a modeled scenario. All nine examples use fictional data.

## Open a local study

1. Extract the source kit. On Windows, double-click **Start planner.cmd**. From a terminal on Windows or Linux, use `python -m warehouse_sim serve --open`. Python 3.13 or 3.14 is required. The standard-library planner works offline.
2. Keep the terminal open. The server listens on a randomly selected port on this computer. If the browser does not open, copy the printed loopback address. Close the terminal with Ctrl+C to stop the server.
3. **Eight jobs** opens with plan A pinned as the individual policy on **Current**. Plan B uses **Near slot** and **Two singles, then pairs**. Both plans share the same orders, clocks, travel and handling rates. The comparison uses one picker.
4. **Export study** saves a versioned JSON file. To reopen it, choose **Import**. The planner recomputes the results, ignoring old calculated values. It also accepts a standalone `warehouse.v1` scenario. A failed import leaves the last valid comparison in place. Reloading the page resets the workspace. Export before switching examples if you want to keep changes.

The portable application also works as `python dist/warehouse-kit-1.0.0.pyz serve --open` when built locally. A bare `python dist/warehouse-kit-1.0.0.pyz` opens the planner directly. Use a private computer. Anyone with access to this local user session might see files you open or export.

## Independent acceptance exercise

Use this exercise to reproduce the comparison with fictional data. Work through it on your own or compare results with another planner.

1. Starting at **Eight jobs**, compare individual picking on both layouts. Which part of the labor difference can you attribute to the proposed shelf position?
2. Leave the baseline unchanged. Choose **Two singles, then pairs** for the proposal. Find the machine delay associated with J3. Use **Inspect** to explain its start and end. Identify the metric that became worse.
3. Try **Pairs only** on **Near slot**. Open **Stress tests** and select **Run tests** with a two-second delay. Inspect the first delayed trip. Which order misses its deadline?
4. Remove the delay using the **Trip 1 +2 s** control. Restore **Two singles, then pairs**. Retest every trip and choose **Find groups** with a six-second idle limit. Which grouping protects every deadline?
5. Export the study, change examples and reimport it. Check the two selected policies and the labor, late-kit and starvation results. Repeat the rush job and identify which job loses its deadline.

Compare your results with the [decision table](../README.md#decision-table). The exercise checks reproducibility. An operational benefit would require separate observations.

## Read the timeline

The large figures are for B. Each smaller A value is the baseline, and a signed difference is B minus A. Green shows a reduction. A longer kit queue is flagged in amber because the shift can accumulate more finished material.

- Pick a trip, machine bar or striped wait to synchronize the job history and map. Use left or right on a timeline bar to move through jobs and up or down to switch plans. The table also gives the times as text. On a phone, scroll the table horizontally for all columns.
- A cart can release one checked kit before another. **Inspect** lists every job check plus any failed check, corrective travel and recheck. Each route animation illustrates the path at playback speed. The event log contains the actual modeled timestamps.
- Labor counts each worker's charged seconds. Elapsed time ends at the last verified delivery. The final job end includes manufacturing. Two concurrent workers can spend more labor seconds than the duration of the shift.
- Amber intervals show a staffed, otherwise eligible machine waiting for its kit. Gray hatching covers unavailable time. Kit queue runs from handoff to start, including closures. Missing schedule data produces unknown starvation.
- Select **Exceptions** to find late, starved or unresolved jobs in either plan. Compare the selected row's **A** and **B** handoffs. An incomplete plan has no service recommendation.

## Try another floor before moving stock

Keep plan A fixed. Set both plans to the same policy and layout. In **Edit scenario → Proposal layout**, choose **Copy layout**. This preserves the original. Set new locations, declared move labor and a storage assignment. Apply the comparison. If both plans still reference the same layout, editing that layout affects both.

For the supplied eight jobs, one compatible slot is vacant at 6 m. Plan B uses that vacancy for `J1.2`. The example assumes the relocation happened before the wave with no one-time labor charged to it. Enter a nonzero move cost to test the first wave. It costs 24 modeled labor seconds to erase the nominal gain. Do not silently spread a one-time cost over an arbitrary number of waves.

Compare three changes separately. Start with location only, try policy only on the current layout, then combine them. Use **Stress tests** to evaluate the resulting policy. Hold the storage seed constant across a matched comparison, then test other seeds independently. Actual bin sizes, item compatibility, available stock, planned replenishment and walking paths must be checked before using a real layout.

**Full JSON** exposes both plans plus the scenario. Use it for one-way graphs, stock events, shift windows, machine outages, weight and volume limits and prerequisites. Fix the indicated input before applying again. **Cancel** or Escape closes the draft. See [the scenario contract](scenarios.md) for details.

## Experiments

- **Test every trip** starts from the undelayed proposal and adds the selected delay once per run. Inspect a row to load exactly that disruption. Remove it to restore the undelayed plan.
- **Find groups** starts afresh with a single picker and the proposal layout, using the same delay. It considers consecutive safe groups, charging singletons as individual trips. A limited search cannot prove no other solution exists.
- **Find a crossover** changes one parameter at a time on the proposal layout. Select **Current** to reproduce the one-aisle thresholds in the decision table. Lateness can increase when labor falls.
- **Test sequence** keeps the proposal's checked deliveries fixed. If the optional solver is missing, the current feasible schedule is returned and labeled. The suggested order may relax an input-order preference. Encode real prerequisites explicitly.

## More fictional cases

| Example | What to inspect |
| --- | --- |
| Slow sorting | A bulk trip walks only 20 m. Raising sort time to 8 modeled seconds per pick makes all eight kits late. |
| Held stock | Two cartons have arrived, but only 15 of the 16 required pieces are initially eligible. Inspect the lot and handoff evidence separately. |
| Two aisles | The rear crossover shortens the legal tour from 48 m to 28 m with the same picks. |
| Rush job | J3 arrives while a trip is in progress. Compare dispatch at the next safe departure with FIFO, then try a separate urgent picker by setting both plans to two pickers and reserving one in B. |
| Shared floor | Examine overlapping work, bench queues and occupation of shared aisle segments. |
| Storage strategy | Compare dedicated, frequency-based and seeded random positions using the same policy. |
| Replenishment | A transfer uses eight worker seconds across a break before material is available. |
| Moved during picking | The item moves while the worker travels. Inspect the failed check, corrective trip and second verification. |

[Reported observations and handoffs](evidence.md) describe separate, read-only evidence inputs. Nothing in an exported comparison authorizes operational release.

# Warehouse Picking & Manufacturing Simulator

[![Offline simulator checks on main](https://github.com/Echo-Scorpion/picking-and-manufacturing/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Echo-Scorpion/picking-and-manufacturing/actions/workflows/checks.yml) · [Apache-2.0](LICENSE)

**Can a shorter route leave more jobs waiting for material?** Yes. In the fictional eight-job study, a single bulk trip cuts walking from 128 m to 20 m. Its sort delays the first verified kit until modeled second 86. A machine ready at 30 waits 56 seconds for that kit.

Use this offline planner to compare two layouts or picking policies under the same demand, staffing and manufacturing schedule. Inspect each checked handoff and machine interval, delay a trip, try a rush order or test a proposed shelf move. No external account or ERP connection is required.

## Try one kit

Use Python 3.13 or 3.14. The simulator, planner and examples run from source with the standard library alone. From an extracted source kit or a checkout, run the following commands in the project directory. Use `python3` if that is the name of your Python interpreter.

```sh
python -m warehouse_sim run crossing --layout "Front only" --route exact
python -m warehouse_sim run crossing --layout "Rear crossover" --route exact
```

Both commands print JSON for the same fictional job. The picker must collect two items and check the kit. The line opens at modeled second 40, which is also the kit deadline. Look for these fields.

| Layout | `walk_m` | `finish_s` | `late` | `starvation_s` | `production_end_s` |
| --- | ---: | --- | --- | ---: | ---: |
| Front only | 48 | `[54]` | `["K"]` | 14 | 74 |
| Rear crossover | 28 | `[34]` | `[]` | 0 | 60 |

At one second per meter, the shorter route saves 20 modeled seconds. Four seconds of picking and a two-second check still count. With the crossover, the kit arrives six seconds before the line opens, so production finishes only 14 seconds earlier. The eight-job comparison below shows why shorter routes can also make the line wait longer.

## Open the planner

Run the command below or double-click **[Start planner.cmd](Start%20planner.cmd)** on Windows. Choose **Two aisles** to see the routes above.

```powershell
python -m warehouse_sim serve --open
```

The terminal prints a local address if your browser does not open. Ctrl+C stops the server. The app stores no scenarios on the server. Use **Export study** before reloading and **Import** to recompute it. Use fictional or properly de-identified inputs.

Choose **Eight jobs**. A is the baseline and B is the proposal. The large figures show B. Select the striped wait on Line 1 and open **Inspect** to follow job J3.

| Modeled second | What happens in plan B | Time Line 1 has waited for J3 |
| ---: | --- | ---: |
| 70 | Line 1 is ready. The kit is still in transit. | 0 s |
| 72 | Travel ends. The final kit check begins. | 2 s |
| 74 | The kit passes inspection and Line 1 starts J3. | 4 s |

All four seconds count as starvation. A checked kit waiting for a busy machine contributes to kit queue instead. In **Stress tests**, choose **Run tests** to delay each trip separately. Follow the [comparison exercise](docs/guide.md#independent-acceptance-exercise) to separate the effect of moving one part from the effect of changing the picking policy.

Start with [the planner walkthrough](docs/guide.md), [scenario and API reference](docs/scenarios.md), [observation and evidence formats](docs/evidence.md) or [verification and packaging](docs/verification.md).

## Install the commands and Python library

Installation is optional. In a fresh checkout, create an isolated environment with `python -m venv .venv`. Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell. Run these commands from the checkout.

```sh
python -m pip install .
warehouse-sim demo
```

Building from source can require access to a package index for the build tools. For offline installation from an existing local wheel, use `python -m pip install --no-index --no-deps dist/warehouse_kit_simulator-1.0.0-py3-none-any.whl`. The installed module is `warehouse_sim`. The `tools` and `tests` commands in this guide run from the source tree.

## Decision table

All durations below are **modeled seconds**. Eight jobs require 16 picks. One picker walks at 1 second per meter and spends 2 seconds per pick, tote placement, bench-sort line and final check. The staffed machine opens at 30 and processes one job every 20 seconds in order. Only the slow-sort row changes bench handling to 8 seconds per pick.

| Layout and policy | Walk (m) | Labor | Late kits | Mean kit queue | Starved | Last job ends |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current · individual | 128 | 176 | 1 | 4 | 6 | 196 |
| Current · four-tote cluster | 40 | 120 | 2 | 37 | 24 | 214 |
| Current · bulk then sort | 20 | 100 | 3 | 63 | 56 | 246 |
| Current · bulk with slow sort | 20 | 196 | 8 | 63 | 152 | 342 |
| Near slot · pairs only | 68 | 148 | 0 | 11 | 0 | 190 |
| Near slot · two singles, then pairs | 80 | 152 | 0 | 12 | 4 | 194 |

**Trial candidate** — Move only `J1.2` from 8 m to a compatible vacancy at 6 m. Supply J1 and J2 individually, followed by J3–J4, J5–J6 and J7–J8. The work center waits for J3 from 70 to 74. The proposal saves 24 labor seconds, eliminates J8’s miss and raises mean finished-kit waiting by 8 seconds.

Delaying any one proposal trip by 2 seconds before checks gives at most 154 labor seconds, zero missed kit deadlines and at most 6 seconds of starvation. The quicker pairs-only option misses J1 when its first trip is delayed. These results assume the move was completed before the wave, with no relocation charge in this particular run. Test your own move costs, bin compatibility and schedules before drawing conclusions.

The bulk-versus-cluster labor crossover is between 3 and 4 seconds of sort time per line. On the current floor, cluster causes less starvation at a 17-second machine cycle and individual picking wins at 18. Compare with the **Stress tests** sweeps. No real productivity improvement has been measured.

## Headless use

```powershell
python -m warehouse_sim demo
python -m warehouse_sim samples
python -m warehouse_sim run eight --layout "Near slot" --policy protected
python -m warehouse_sim stress eight --layout "Near slot" --policy protected --delay 2
python -m warehouse_sim search eight --layout "Near slot" --idle-limit 6
python -m warehouse_sim run rush --dispatch priority
python -m warehouse_sim audit stock handoffs
python -m tools.acceptance
```

```python
from warehouse_sim import Individual, ProtectEarlyOrders, compare_scenarios
from warehouse_sim.catalog import sample

study = compare_scenarios(
    demand=sample("eight"),
    baseline="Current",
    candidate="Near slot",
    policies=[Individual(), ProtectEarlyOrders(count=2, then_group=2)],
)
print([(r["layout"], r["labor_s"], r["late"]) for r in study["runs"]])
```

The four runs take 176, 156, 172 and 152 modeled labor seconds, respectively. Comparing individual picks on both layouts isolates the four seconds saved by the shelf move. The change in grouping saves another 20 on the new layout. `warehouse_sim.study.replay` and `python -m warehouse_sim replay kit-study.json` recompute an exported comparison.

## Limits and observations

- The model uses specified rates, capacities and elapsed-time windows. A missing work-center schedule makes starvation unknown. Without a supply ledger, the simulation assumes stock is available.
- The group search screens consecutive groups for one picker. Its result is limited to the alternatives evaluated. A bounded optional solver can return a labeled feasible fallback.
- Scenario runs have `basis: modeled`. The single-aisle packet format uses `status: simulated` on a successful comparison. Its times are modeled too. The **Evidence** tab and the `audit` and `trials` commands read separate reported records. The included handoff is fictional. A matching delivery record establishes neither machine operation nor a measured productivity gain. The simulator makes no operational writes.
- Use only a trusted local computer. Keep operational exports out of version control and out of bug reports. See [security and reporting](SECURITY.md).

## Single-aisle contract

The one-aisle adapter, `simulate(packet, policy)` and `compare(packet)` share the [packet contract](SPEC.md). The directory name has no business meaning. The checker reads the six supplied pairs and can run the adapter on fresh copies.

```powershell
python app.py examples/01-eight-orders
python verify.py
python verify.py --run python app.py
python -m unittest discover -s tests
```

| Case | Input | Decision |
| --- | --- | --- |
| [01-eight-orders](examples/01-eight-orders/) | [input.json](examples/01-eight-orders/input.json) | [Expected JSON](expected/01-eight-orders.json) |
| [02-slow-sort](examples/02-slow-sort/) | [input.json](examples/02-slow-sort/input.json) | [Expected JSON](expected/02-slow-sort.json) |
| [03-partial-cart](examples/03-partial-cart/) | [input.json](examples/03-partial-cart/input.json) | [Expected JSON](expected/03-partial-cart.json) |
| [04-three-way-tie](examples/04-three-way-tie/) | [input.json](examples/04-three-way-tie/input.json) | [Expected JSON](expected/04-three-way-tie.json) |
| [05-duplicate-order](examples/05-duplicate-order/) | [input.json](examples/05-duplicate-order/input.json) | [Expected JSON](expected/05-duplicate-order.json) |
| [06-repeated-stop](examples/06-repeated-stop/) | [input.json](examples/06-repeated-stop/input.json) | [Expected JSON](expected/06-repeated-stop.json) |

## Integration and distribution

The default CI runs the core checks on Windows and Linux with Python 3.13 and 3.14. The [optional checks](docs/verification.md#optional-checks) use OR-Tools for routing and scheduling, SimPy for an independent queue replay and Playwright for the browser. They run separately on request. The planner retains a feasible policy if the optional solver is unavailable.

The [verification guide](docs/verification.md) includes the offline source kit, standalone Python application, wheel and local acceptance commands.

All sample orders, layouts, supply events and reported records in this repository are fictional. [SimPy](https://simpy.readthedocs.io/en/latest/) and [OR-Tools routing](https://developers.google.com/optimization/routing) provide background. See [dependency and data attribution](docs/verification.md#dependencies-and-data) for the optional tools.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for a first change, test commands and reporting guidance. Copyright 2026 Echo-Scorpion. Licensed under the [Apache License 2.0](LICENSE) (`Apache-2.0`). See [NOTICE](NOTICE).

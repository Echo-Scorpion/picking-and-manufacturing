# Contributing

Start with the [one-kit example](README.md#try-one-kit). It takes one picker through a route, a final check and a machine start. For a first change, try to express a decision that a planner could check by hand.

The [code of conduct](https://github.com/Echo-Scorpion/picking-and-manufacturing/blob/main/CODE_OF_CONDUCT.md) covers scenario discussions, issue reports and reviews.

## Report a problem or suggest a change

Search existing issues first. Include a minimal **fictional** input, the command or planner steps, the expected decision, what happened and your Python and operating system versions. For a browser issue, include the browser and viewport size. Keep identifying details, operational exports and customer data out of the report. Follow [SECURITY.md](SECURITY.md) for sensitive concerns.

For a new policy, explain which decision changes, what stays fixed and when a simpler rule wins. State the limits on slots, totes, labor and station time. A comparison needs a control, a candidate and the same demand on both sides.

## Make a change

1. Use Python 3.13 or 3.14 on a branch from `main`. The core tests need only the standard library.
2. Add a small example that distinguishes the proposed behavior. Compute the expected answer independently. For example, a kit checked exactly at its deadline is on time. A deadline one second earlier changes its lateness and leaves its route and finish unchanged.
3. Keep policy choices separate from time, stock and resource accounting. Charge every pick, correction and final check. Unknown stock or schedule information must stay visible. See the [packet contract](SPEC.md) and [scenario extension points](docs/scenarios.md#extension-and-solver-boundaries).
4. Update the relevant example and reference when an interface changes. Keep modeled results and reported observations separate. Use synthetic records for tests.
5. Check `git status --short` and `git diff --cached`. The root and documentation allowlists in `.gitignore` keep local files private. For a new distributable path, check `.gitignore`, `MANIFEST.in`, `pyproject.toml` and `tools/package.py`. Include only the paths the change needs.

## Verify before a pull request

From the source directory run the following commands with Python assertions enabled.

```sh
python verify.py --run python app.py
python -m unittest discover -s tests
python -m tools.acceptance
python -m tools.package
python -m tools.check_package
```

If you use Ruff, run `python -m ruff check warehouse_sim tests tools app.py` and `python -m ruff format --check warehouse_sim tests tools app.py`. For interface or solver changes, follow the [optional checks](docs/verification.md#optional-checks). For packaging changes, check an installed wheel outside the checkout.

Explain what changed, include one before-and-after decision, list commands actually run and note any skipped checks. Use fictional data in screenshots. Include only material you have the right to contribute under [Apache-2.0](LICENSE). Preserve any applicable attribution and flag third-party code, assets or data for review.

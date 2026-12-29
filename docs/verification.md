# Local release verification

## Quick checks

Use a fresh source directory with Python 3.13 or 3.14. The standard-library checks need no index access, live server or credentials.

```powershell
python verify.py
python app.py examples/01-eight-orders
python verify.py --run python app.py
python -m unittest discover -s tests
python -m tools.acceptance
```

The first command checks packet structure and paired JSON only. The second prints the adapter output. The third runs the real adapter on fresh copies of every input and checks preservation. The test suite adds independent examples, generated cases, calendar and material failures, HTTP requests and caller recovery. The acceptance script compares the search to an independent calculation using seven possible cuts, tests the two policy switches and audits positive and negative evidence. Run with Python assertions enabled.

## Dependencies and data

The core uses the Python standard library. All included orders, demand, layouts, supply events, evidence and test rows are fictional. No operational observations or customer records are distributed. The UI uses local SVG, CSS, JavaScript and system fonts. There are no bundled third-party libraries or browser binaries.

| Separate installation | Use | Upstream terms |
| --- | --- | --- |
| [OR-Tools](https://pypi.org/project/ortools/9.15.6755/) | Optional route search and CP-SAT scheduling | Apache-2.0 |
| [SimPy](https://pypi.org/project/simpy/4.1.2/) | Independent queue replay | MIT |
| [Playwright for Python](https://pypi.org/project/playwright/) | Browser checks | Apache-2.0 |

Python, build tools, optional packages, transitive dependencies and any browser retain their own licenses. The project [license](../LICENSE) and [notice](../NOTICE) cover the distributed project files. Review upstream notices separately before redistributing any dependency.

## Build environment

Use an empty output directory and a fresh Python 3.13 or 3.14 virtual environment with pip. Follow [installation](../README.md#install-the-commands-and-python-library) to activate it. For repeatable wheel builds, install the pinned, hashed build tools.

```sh
python -m pip install --only-binary=:all: --require-hashes -r build-tools.txt
```

For a disconnected build, download those wheels on a connected machine running the same operating system and Python version. Use `python -m pip download --only-binary=:all: --require-hashes -r build-tools.txt -d wheelhouse`, then add `--no-index --find-links wheelhouse` to the install command on the offline machine. Never include the wheelhouse in a project distribution.

## Optional checks

These checks require additional packages from a package index or a suitable local wheelhouse. After preparing the build environment, run the following commands from the source directory.

```powershell
python -m pip install --no-build-isolation ".[solver,reference,browser]"
python -m tools.check_extras
python -m tools.check_browser --screenshots work/ui
```

Set `BROWSER_PATH` to an already installed compatible Chromium executable for the optional browser check. Without that variable Playwright uses its managed Chromium, which must already be available. A development machine may provision it separately with `python -m playwright install chromium`. No browser download is performed by the runtime or tests.

The solver check requires a real OR-Tools route and CP-SAT solution. It verifies every route stop, legal manufacturing placement and preservation of checked handoffs. The SimPy cross-check replays 16 one-line queues, independently of the production scheduler. The optional dependencies are pinned for the solver and reference checks. Solver startup and wall-clock budgets do not represent manufacturing durations.

The browser check creates one short-lived local server. It tests screen widths down to 320 pixels, selects timeline jobs, recovers after invalid JSON, compares layouts, tests every trip, changes groups, downloads and reimports a study, checks unknown machine data, imports reported trials and audits a fictional handoff. It records no user activity. Optional screenshots show only included examples.

## Local artifacts

```powershell
python -m tools.package --wheel
python -m tools.check_package --wheel
```

Without `--wheel`, both commands work with only the standard library. Wheel creation uses the build tools installed above without build isolation in a fresh staging directory. Wheel verification uses the invoking Python's pip to install the local wheel in a new virtual environment with `--no-index --no-deps`. Build a fresh source directory before running checks if you change code.

| File under `dist/` | Contents |
| --- | --- |
| `warehouse-kit-1.0.0.zip` | Selected source, launcher, tests, documentation, fictional examples, CI definition and packaging helpers |
| `warehouse-kit-1.0.0.pyz` | Standard-library executable Python application, embedded assets and fictional scenarios |
| `warehouse_kit_simulator-1.0.0-py3-none-any.whl` | Optional local library installation and `warehouse-sim` / `warehouse-case` console commands |
| `SHA256SUMS.txt` | Digests for this local build |

The checker verifies the manifest and member allowlist and compares each packaged file with the selected source, using the builder’s newline normalization. A stale application fails even if the manifest has been regenerated. The ZIP and Python application contain `LICENSE` and `NOTICE` at their respective roots. The wheel carries the same files under `.dist-info/licenses/` and declares `License-Expression: Apache-2.0`.

The checker extracts a new source tree under a path with spaces, runs the packet checker, complete unit suite and acceptance script, then launches the application archive and separately installed wheel from a different working directory. It checks the CLI decision, each disruption, rush dispatch, stock quantities, delivery audit, correction case, page and static assets. The installed `warehouse-case` command must also pass the original six cases. Each test server is shut down afterward. Try the application directly with `python dist/warehouse-kit-1.0.0.pyz demo`.

## Acceptance criteria

The fictional control uses 176 modeled labor seconds, has one late kit and loses six staffed machine seconds. On **Near slot**, the **Two singles, then pairs** plan must meet all three limits in the undelayed run and each single two-second trip delay. It must finish with zero late kits, at most 154 labor seconds and at most six seconds of starvation. The **Pairs only** plan is a counterexample. Its first delayed trip misses J1. All six original packet decisions must match. The evidence suite must produce zero false confirmations. See [the decision table](../README.md#decision-table) and [the independent exercise](guide.md#independent-acceptance-exercise).

These checks exercise fictional workloads. Only a separate, appropriately designed [observation study](evidence.md#paired-observations) can establish an operational benefit.

## Prepare a release candidate

1. Start from a clean checkout of the intended commit. Record `git rev-parse HEAD` and verify `git status --porcelain` is empty. Confirm `__version__` and the package version agree. Review changes to examples, third-party notices and runtime dependencies.
2. Follow the build steps above and run `python -m tools.check_package --wheel`. Use a fresh output directory on every attempt. If a file is locked or a command fails, close the reader and rebuild the entire set. Keep only a set whose checksums and contents pass.
3. For a repeatability check, run `python -m tools.package --wheel --output work/rebuild` with the same Python, build tools and OS. Compare `dist/SHA256SUMS.txt` with `work/rebuild/SHA256SUMS.txt`. The builder fixes timestamps, source line endings and ZIP member order. Different toolchains can produce different bytes.
4. To inspect a conventional Python source distribution separately, use `python -m build --no-isolation --sdist --outdir work/sdist` in a clean checkout. Inspect its member list, metadata, `LICENSE` and `NOTICE` and test building a wheel from it. This tarball is separate from the three-file checksum manifest.
5. Verify the documented example outside the checkout, inspect the browser on a narrow and wide screen when it changes, and record the checks actually run. Keep real observations, local exports and private notes out of the package. If any check fails, fix the source and repeat on the new commit.

The [GitHub Actions workflow](../.github/workflows/checks.yml) checks Windows and Ubuntu with Python 3.13 and 3.14. Pushes to `main` and pull requests run this matrix only when the repository visibility is explicitly `public`. Otherwise GitHub skips both jobs before assigning a runner.

For a manual run at any visibility, check runner costs first, then choose **Actions → Offline simulator checks → Run workflow**. Select **Include optional solver and browser checks** to run those checks after the matrix passes. The workflow uses pinned actions and read-only repository access. It uploads no artifacts and creates no tags or releases.

"""The same pinned comparison is reproducible in a browser or in a batch job."""

from .engine import run_scenario
from .planning import fingerprint
from .validation import array, record, require


def pair(scenario, plans):
    """Replay both plans from a single immutable demand and resources snapshot."""
    require(len(array(plans, "plans")) == 2, "Choose two plans")
    runs = []
    for entry in plans:
        record(entry, "plan", ("policy", "layout", "disruption"))
        require("policy" in entry, "Select a policy")
        runs.append(run_scenario(scenario, **entry))
    return dict(
        schema="warehouse.comparison.v1",
        basis="modeled",
        revision=scenario["revision"],
        snapshot=fingerprint(scenario),
        runs=runs,
    )


def replay(study):
    """Deliberately ignore any previously calculated output from an export."""
    record(study, "study", ("schema", "scenario", "plans", "result", "basis"))
    require(study.get("schema") == "warehouse.study.v1", "Expected warehouse.study.v1")
    require(study.get("basis", "modeled") == "modeled", "Expected modeled study")
    return pair(study.get("scenario"), study.get("plans"))

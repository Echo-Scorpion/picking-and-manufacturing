"""A reproducible, fictional control, counterfactual and losing alternative."""

from .catalog import sample
from .engine import run_scenario
from .planning import fingerprint, stress
from .policies import Cluster, ProtectEarlyOrders


def demo():
    data = sample("eight")
    candidate = ProtectEarlyOrders(2, 2)
    current = run_scenario(data, "individual", layout="Current")
    proposed = run_scenario(data, candidate, layout="Near slot")
    evidence = stress(data, candidate, layout="Near slot", delay_s=2)
    fragile = stress(data, Cluster(2), layout="Near slot", delay_s=2)
    passed = (
        evidence["complete"]
        and len(evidence["cases"]) == 6
        and evidence["worst_labor_s"] <= 154
        and evidence["max_late"] == 0
        and evidence["worst_starvation_s"] <= 6
    )
    fields = (
        "walk_m",
        "labor_s",
        "late",
        "finish_s",
        "queue_mean_s",
        "starvation_s",
        "production_end_s",
    )
    return dict(
        basis="modeled",
        snapshot=fingerprint(data),
        decision="meets modeled limits" if passed else "review",
        current={k: current[k] for k in fields},
        proposed={k: proposed[k] for k in fields},
        delta={k: proposed[k] - current[k] for k in fields if isinstance(current[k], (int, float))},
        stress=evidence,
        pairs_only=fragile,
    )

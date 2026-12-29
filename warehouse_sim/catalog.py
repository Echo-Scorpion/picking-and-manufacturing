"""Self-contained, fictional examples also included in the offline distribution."""

import json
from importlib.resources import files

from .validation import require

SAMPLES = ("eight", "slow", "stock", "crossing", "rush", "shared", "storage", "refill", "recovery")


def sample(name):
    require(name in (*SAMPLES, "handoffs"), "No such sample")
    raw = files("warehouse_sim").joinpath("samples", name + ".json").read_text(encoding="utf-8")
    return json.loads(raw)

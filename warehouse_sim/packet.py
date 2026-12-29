"""The original, one-aisle public contract. All times are modeled seconds."""

from dataclasses import dataclass

from .validation import array, choice, integer, label, record

METHODS = ("individual", "cluster", "batch")
RATE_FIELDS = ("seconds_per_m", "pick_s", "check_s", "tote_drop_s", "bench_sort_s", "totes")


@dataclass(frozen=True)
class Costs:
    walk_s: int
    pick_s: int
    place_s: int
    sort_s: int
    check_s: int

    @property
    def field_s(self):
        return self.walk_s + self.pick_s + self.place_s


def costs(rates, mode, distance, picks, orders):
    """One owner for per-pick and per-kit charges across both models."""
    return Costs(
        distance * rates["seconds_per_m"],
        picks * rates["pick_s"],
        picks * rates["tote_drop_s"] if mode == "cluster" else 0,
        picks * rates["bench_sort_s"] if mode == "batch" else 0,
        orders * rates["check_s"],
    )


def validate_rates(data):
    for key in RATE_FIELDS:
        integer(data.get(key), key, int(key in ("seconds_per_m", "totes")))


def validate_packet(data):
    record(data, "packet", (*RATE_FIELDS, "orders"))
    validate_rates(data)
    seen = set()
    for i, order in enumerate(array(data.get("orders"), "orders", nonempty=True)):
        name = f"orders[{i}]"
        record(order, name, ("id", "picks_m", "due_s"))
        key = label(order.get("id"), f"{name}.id")
        if key in seen:
            return {"status": "invalid", "code": "duplicate_order", "id": key}
        seen.add(key)
        integer(order.get("due_s"), f"{name}.due_s", None)
        for position in array(order.get("picks_m"), f"{name}.picks_m", nonempty=True):
            integer(position, f"{name}.picks_m[]")
    return None


def _method(data, policy):
    orders = data["orders"]
    width = {"individual": 1, "cluster": data["totes"], "batch": len(orders)}[policy]
    finish, late = [], []
    clock = walk = 0
    for i in range(0, len(orders), width):
        trip = orders[i : i + width]
        distance = 2 * max(max(order["picks_m"]) for order in trip)
        picks = sum(len(order["picks_m"]) for order in trip)
        work = costs(data, policy, distance, picks, len(trip))
        walk += distance
        clock += work.field_s + work.sort_s
        for order in trip:
            clock += data["check_s"]
            finish.append(clock)
            if clock > order["due_s"]:
                late.append(order["id"])
    return dict(walk_m=walk, finish_s=finish, elapsed_s=clock, late=late)


def simulate(data, policy):
    """Return the selected policy's totals or the duplicate-order finding."""
    choice(policy, METHODS, "policy")
    return validate_packet(data) or _method(data, policy)


def compare(data):
    """Compare the reference policies. Fastest refers only to the last check."""
    if error := validate_packet(data):
        return error
    methods = {name: _method(data, name) for name in METHODS}
    best = min(row["elapsed_s"] for row in methods.values())
    return {
        "status": "simulated",
        "methods": methods,
        "fastest": [k for k, row in methods.items() if row["elapsed_s"] == best],
    }

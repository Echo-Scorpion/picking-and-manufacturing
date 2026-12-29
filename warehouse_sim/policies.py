"""Grouping choices have no ability to change the clock or rewrite demand."""

from dataclasses import asdict, dataclass
from types import EllipsisType

from .validation import array, choice, integer, record, require

PROTECTED_SINGLES = 2
PROTECTED_WIDTH = 2


@dataclass(frozen=True)
class Policy:
    kind: str
    max_orders: int | None | EllipsisType = ...
    protect: int | EllipsisType = ...
    dispatch: str = "fifo"
    route: str = "simple"
    groups: tuple[int, ...] = ()
    reserve_rush: bool = False
    budget_ms: int = 100

    def __post_init__(self):
        # Omitted arguments select the preset. Explicit zero singles and a
        # null group limit (full cart) must survive a study round trip.
        protected = self.kind == "protected"
        if self.max_orders is ...:
            object.__setattr__(self, "max_orders", PROTECTED_WIDTH if protected else None)
        if self.protect is ...:
            object.__setattr__(self, "protect", PROTECTED_SINGLES if protected else 0)

    def settings(self):
        return dict(asdict(self), groups=list(self.groups))


def Individual():
    return Policy("individual")


def Cluster(max_orders=None):
    return Policy("cluster", max_orders)


def ProtectEarlyOrders(count=PROTECTED_SINGLES, then_group=PROTECTED_WIDTH):
    return Policy("protected", then_group, count)


def policy_for(raw, count, totes):
    if isinstance(raw, Policy):
        raw = raw.settings()
    if isinstance(raw, str):
        raw = {"kind": raw}
    record(raw, "policy", Policy.__dataclass_fields__)
    p = Policy(**dict(raw, kind=raw.get("kind")))
    choice(p.kind, ("individual", "cluster", "batch", "protected", "groups"), "policy.kind")
    choice(p.dispatch, ("fifo", "priority", "due"), "dispatch")
    choice(p.route, ("simple", "exact", "ortools"), "route")
    if p.max_orders is not None:
        integer(p.max_orders, "max_orders", 1)
    integer(p.protect, "protect")
    integer(p.budget_ms, "budget_ms", 1, 5000)
    require(type(p.reserve_rush) is bool, "reserve_rush must be boolean")
    if p.kind == "groups":
        for size in array(raw.get("groups"), "groups", nonempty=True):
            integer(size, "group width", 1, totes)
        require(sum(p.groups) == count, "Group widths must cover all jobs exactly once")
        require(p.dispatch == "fifo" and not p.reserve_rush, "Fixed groups require FIFO dispatch")
    else:
        require(not p.groups, "Explicit groups require the groups policy")
    return p


def rank(order, dispatch):
    if dispatch == "priority":
        return (-order.get("priority", 0), order["due_s"])
    if dispatch == "due":
        return (order["due_s"],)
    return ()


def formation(policy, first, served, size, totes):
    if policy.kind == "groups":
        width = policy.groups[served]
        return ("individual" if width == 1 else "cluster"), width
    if policy.kind == "individual" or (policy.kind == "protected" and served < policy.protect):
        return "individual", 1
    if policy.dispatch == "priority" and first.get("priority", 0):
        return "individual", 1
    if policy.kind == "batch":
        return "batch", policy.max_orders or size
    return "cluster", min(totes, policy.max_orders or totes)

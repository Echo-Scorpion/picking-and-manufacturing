"""Exact lot balances. Reported receipts, release, allocation and transport differ."""

from collections import Counter
from heapq import heappop, heappush

from .calendar import FOREVER, staffed, windows, work
from .validation import array, choice, integer, label, record, require

# A transfer already in flight finishes before other events at that instant.
KINDS = (
    "arrival",
    "promise",
    "receive",
    "clear",
    "release",
    "reserve",
    "hold",
    "return",
    "replenish",
)
BASE_FIELDS = ("id", "kind", "sku", "lot", "at_s", "qty", "unit", "known_s")


def needs(order):
    result = Counter()
    for line in order["lines"]:
        result[line["sku"]] += line["qty"]
    return result


class Ledger:
    """The caller advances time. Allocation is atomic across the entire trip."""

    def __init__(self, supply, *, revision="1", _physical_time=False):
        record(
            supply,
            "supply",
            (
                "events",
                "pack_sizes",
                "as_of_s",
                "receiving_windows",
                "inspection_windows",
                "replenisher_windows",
            ),
        )
        self.lots = {}
        self.revision = revision
        self.reservation_revisions = {}
        self._queue = []
        self.duplicates, self.excluded, self.opportunities = [], [], []
        self.tasks, self.history = [], []
        self.worker_free = self.labor = 0
        self.receiving = windows(supply.get("receiving_windows"), "receiving_windows")
        self.inspection = windows(supply.get("inspection_windows"), "inspection_windows")
        self.schedule = windows(supply.get("replenisher_windows"), "replenisher_windows")
        packs = record(supply.get("pack_sizes", {}), "pack_sizes")
        for sku, sizes in packs.items():
            label(sku, "pack SKU")
            for unit, size in record(sizes, "pack sizes").items():
                require(label(unit, "pack unit") != "each", "Each is the base unit")
                integer(size, f"{sku} pack size", 1)
        cutoff = integer(supply.get("as_of_s", FOREVER), "as_of_s")
        seen = {}
        delayed = False
        for raw in array(supply.get("events"), "supply.events"):
            record(raw, "supply event")
            key = label(raw.get("id"), "event.id")
            kind = choice(raw.get("kind"), KINDS, f"{key}.kind")
            extra = {
                "reserve": ("owner", "revision"),
                "release": ("owner", "revision"),
                "clear": ("to",),
                "replenish": ("duration_s",),
            }
            record(raw, key, (*BASE_FIELDS, *extra.get(kind, ())))
            sku = label(raw.get("sku"), f"{key}.sku")
            label(raw.get("lot"), f"{key}.lot")
            qty = integer(raw.get("qty"), f"{key}.qty", 1)
            unit = label(raw.get("unit", "each"), f"{key}.unit")
            factor = 1 if unit == "each" else packs.get(sku, {}).get(unit)
            require(factor, f"No authorized conversion from {unit} for {sku}")
            at = integer(raw.get("at_s"), f"{key}.at_s")
            known = integer(raw.get("known_s", at), f"{key}.known_s")
            if kind in ("reserve", "release"):
                label(raw.get("owner"), f"{key}.owner")
                label(raw.get("revision", revision), f"{key}.revision")
            if kind == "clear":
                choice(raw.get("to", "pick"), ("pick", "reserve"), f"{key}.to")
            if kind == "replenish":
                integer(raw.get("duration_s"), f"{key}.duration_s", 1)
            if key in seen:
                require(seen[key] == raw, f"Conflicting duplicate event {key}")
                self.duplicates.append(key)
                continue
            seen[key] = raw
            if at > cutoff or known > cutoff:
                self.excluded.append(key)
                continue
            if kind == "receive":
                require(staffed(self.receiving, at) == at, f"{key} outside receiving hours")
            if kind == "clear":
                require(staffed(self.inspection, at) == at, f"{key} outside inspection hours")
            if known > at and kind not in ("arrival", "promise"):
                delayed = True
            effective = at if _physical_time else max(at, known)
            heappush(self._queue, (effective, KINDS.index(kind), key, dict(raw, each=qty * factor)))

        # A late posting can mask a physical shortage even when both closing
        # balances agree. Use the same cutoff and replay both clocks at each issue.
        self._physical = (
            Ledger(supply, revision=revision, _physical_time=True)
            if delayed and not _physical_time
            else None
        )
        self._pending_debits = Counter()

    @property
    def next_event(self):
        posted = self._queue[0][0] if self._queue else None
        actual = self._physical.next_event if self._physical else None
        if posted is None or actual is None:
            return posted if actual is None else actual
        return min(posted, actual)

    def advance(self, now):
        if self._physical:
            self._physical.advance(now)
        while self._queue and self._queue[0][0] <= now:
            instant, _, key, event = heappop(self._queue)
            self._apply(event, instant)
            self.history.append(
                dict(
                    id=key,
                    kind=event["kind"],
                    sku=event["sku"],
                    lot=event["lot"],
                    at_s=instant,
                    each=event["each"],
                    **{k: event[k] for k in ("owner", "revision") if k in event},
                )
            )
        if self._physical:
            # A still-unposted replacement cannot offset an unposted debit.
            self._pending_debits.clear()
            for _, _, _, event in self._queue:
                if event["at_s"] > now:
                    continue
                pair = event["sku"], event["lot"]
                if event["kind"] in ("hold", "return", "reserve"):
                    self._pending_debits[pair, None, None] += event["each"]
                elif event["kind"] == "release":
                    version = event.get("revision", self.revision)
                    self._pending_debits[pair, event["owner"], version] += event["each"]

    def _available(self, pair, owner=None, revision=None):
        lot = self.lots.get(pair)
        if not lot:
            return 0
        if owner is None:
            count = lot["free"]
        elif self.reservation_revisions.get((*pair, owner)) == revision:
            count = lot["reserved"].get(owner, 0)
        else:
            return 0
        if self._physical:
            count = max(0, count - self._pending_debits[pair, owner, revision])
            count = min(count, self._physical._available(pair, owner, revision))
        return count

    def _apply(self, event, now):
        sku, batch = event["sku"], event["lot"]
        key, kind, amount = event["id"], event["kind"], event["each"]
        if kind in ("arrival", "promise"):
            self.opportunities.append(
                dict(id=key, kind=kind, at_s=now, receivable_s=staffed(self.receiving, now))
            )
            return
        lot = self.lots.setdefault(
            (sku, batch),
            dict(
                sku=sku,
                lot=batch,
                received=0,
                free=0,
                held=0,
                back=0,
                transit=0,
                reserved={},
                issued=0,
                returned=0,
            ),
        )

        def take(field):
            require(lot[field] >= amount, f"{key} exceeds {field} stock of {sku} in lot {batch}")
            lot[field] -= amount

        if kind == "receive":
            lot["received"] += amount
            lot["held"] += amount
        elif kind == "clear":
            take("held")
            lot["back" if event.get("to") == "reserve" else "free"] += amount
        elif kind == "reserve":
            owner = event["owner"]
            claim = (sku, batch, owner)
            revision = event.get("revision", self.revision)
            require(
                not lot["reserved"].get(owner) or self.reservation_revisions[claim] == revision,
                f"{key} must release the earlier reservation revision first",
            )
            take("free")
            self.reservation_revisions[claim] = revision
            lot["reserved"][owner] = lot["reserved"].get(owner, 0) + amount
        elif kind == "release":
            owner = event["owner"]
            require(lot["reserved"].get(owner, 0) >= amount, f"{key} exceeds reservation")
            require(
                self.reservation_revisions[sku, batch, owner]
                == event.get("revision", self.revision),
                f"{key} cannot release a different reservation revision",
            )
            lot["reserved"][owner] -= amount
            if not lot["reserved"][owner]:
                del lot["reserved"][owner]
            lot["free"] += amount
        elif kind == "hold":
            take("free")
            lot["held"] += amount
        elif kind == "return":
            take("free")
            lot["returned"] += amount
        elif kind == "replenish":
            take("back")
            lot["transit"] += amount
            duration = event["duration_s"]
            spans = work(self.schedule, max(now, self.worker_free), duration)
            require(spans, f"No replenisher window for {key}")
            self.labor += duration
            self.worker_free = spans[-1][1]
            self.tasks.append(
                dict(
                    id=key,
                    sku=sku,
                    qty=amount,
                    spans=[list(s) for s in spans],
                    end_s=self.worker_free,
                )
            )
            heappush(self._queue, (self.worker_free, -1, key, dict(event, kind="restocked")))
        elif kind == "restocked":
            take("transit")
            lot["free"] += amount

    def release_flow(self, order):
        """Record balances just before dispatches at the release instant."""
        owner = order["id"]
        revision = order.get("revision", self.revision)
        demand = needs(order)
        balances = {
            sku: dict(
                received=0,
                held=0,
                cleared=0,
                back=0,
                transit=0,
                free=0,
                reserved_for_job=0,
                reserved_elsewhere=0,
                eligible=0,
                withheld=0,
                issued=0,
                returned=0,
            )
            for sku in demand
        }
        for (sku, batch), lot in self.lots.items():
            if sku not in demand:
                continue
            row = balances[sku]
            for field in ("received", "held", "back", "transit", "free", "issued", "returned"):
                row[field] += lot[field]
            own = 0
            if self.reservation_revisions.get((sku, batch, owner)) == revision:
                own = lot["reserved"].get(owner, 0)
            reserved = sum(lot["reserved"].values())
            row["cleared"] += lot["free"] + lot["back"] + lot["transit"] + reserved
            row["reserved_for_job"] += own
            row["reserved_elsewhere"] += reserved - own
            pair = sku, batch
            eligible = self._available(pair) + self._available(pair, owner, revision)
            row["eligible"] += eligible
            row["withheld"] += lot["free"] + own - eligible
        return [
            dict(sku=sku, required=count, at_release=balances[sku]) for sku, count in demand.items()
        ]

    def plan(self, group):
        """Build a provisional claim, never depleting stock on a partial kit."""
        claims = {}
        used = Counter()
        missing = Counter()
        for order in group:
            owner = order["id"]
            claims[owner] = []
            for sku, requested in needs(order).items():
                left = requested
                matching = sorted(k for k in self.lots if k[0] == sku)
                for source in ("reserved", "free"):
                    for lot_key in matching:
                        lot = self.lots[lot_key]
                        available = (
                            self._available(lot_key, owner, order.get("revision", self.revision))
                            if source == "reserved"
                            else self._available(lot_key) - used[lot_key]
                        )
                        count = min(left, available)
                        if count:
                            claims[owner].append(
                                dict(
                                    sku=sku,
                                    lot=lot["lot"],
                                    qty=count,
                                    source=source,
                                    revision=order.get("revision", self.revision),
                                )
                            )
                            left -= count
                            if source == "free":
                                used[lot_key] += count
                        if not left:
                            break
                    if not left:
                        break
                if left:
                    missing[sku] += left
        return claims, dict(missing)

    def allocate(self, group):
        claims, missing = self.plan(group)
        require(not missing, f"Insufficient eligible stock {missing}")
        self._issue(claims)
        return claims

    def issue_reported(self, order, quantities):
        """Use the recorded lots exactly. Validate the whole kit before issuing any of it."""
        owner = order["id"]
        revision = order.get("revision", self.revision)
        totals = Counter()
        lines = []
        for (sku, batch), count in quantities.items():
            if count <= 0 or self._available((sku, batch), owner, revision) < count:
                return False
            totals[sku] += count
            lines.append(dict(sku=sku, lot=batch, qty=count, source="reserved"))
        if totals != needs(order):
            return False
        self._issue({owner: lines})
        return True

    def _issue(self, claims):
        if self._physical:
            self._physical._issue(claims)
        for owner, lines in claims.items():
            for line in lines:
                lot = self.lots[(line["sku"], line["lot"])]
                if line["source"] == "reserved":
                    lot["reserved"][owner] -= line["qty"]
                    if not lot["reserved"][owner]:
                        del lot["reserved"][owner]
                else:
                    lot["free"] -= line["qty"]
                lot["issued"] += line["qty"]

    def report(self):
        for lot in self.lots.values():
            balance = sum(lot[k] for k in ("held", "free", "back", "transit", "issued", "returned"))
            require(
                balance + sum(lot["reserved"].values()) == lot["received"],
                f"Inventory out of balance at {lot['sku']}",
            )
        return dict(
            lots=list(self.lots.values()),
            duplicates=self.duplicates,
            excluded=self.excluded,
            opportunities=self.opportunities,
            history=self.history,
            tasks=self.tasks,
            pending_events=len(self._queue),
        )

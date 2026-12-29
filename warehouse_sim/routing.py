"""Return routes visit each required pick and return to the dispatch bench."""

from collections import Counter, defaultdict

from .calendar import work
from .network import Network
from .storage import Storage
from .validation import integer, label, record, require, require_feasible


class Layout:
    def __init__(self, raw, orders, exclusive=False):
        record(
            raw,
            "layout",
            ("locations", "move_labor_s", "network", "storage", "seed", "pools", "moves", "bins"),
        )
        self.net = Network(raw["network"]) if "network" in raw else None
        self.bookings = defaultdict(list)
        self.exclusive = exclusive
        self.storage = Storage(raw, orders, self.check, self.proximity)
        self.locations = self.storage.locations

    def check(self, point, sku):
        if self.net:
            require(label(point, "node") in self.net.edges, f"No network node for {sku}")
        else:
            integer(point, f"location {sku}")

    def proximity(self, node):
        if not self.net:
            return node
        depot = self.net.depot
        return self.net.path(depot, node)[0] + self.net.path(node, depot)[0]

    def route(self, orders, policy, now):
        at = self.storage.at(now)
        pickups = [
            dict(job=o["id"], sku=line["sku"], location=at[line["sku"]], qty=line["qty"])
            for o in orders
            for line in o["lines"]
        ]
        stops = Counter(pick["location"] for pick in pickups)
        if self.net:
            path, engine, status = self.net.tour(stops, policy)
        else:
            # Subdivide both ways so shared portions have the same physical key.
            end = max(stops)
            places = self.storage.points if self.exclusive else stops
            points = [0, *sorted(x for x in places if 0 < x <= end)]
            path = points + points[-2::-1]
            engine, status = "out-and-back", "one-aisle minimum"
        origin_picks = stops.pop(path[0], 0)
        legs = []
        for a, b in zip(path, path[1:]):
            length = self.net.edges[a][b] if self.net else abs(a - b)
            legs.append(dict(origin=a, target=b, metres=length, picks=stops.pop(b, 0)))
        require(not stops, "A required stop was skipped")
        return dict(
            walk_m=sum(e["metres"] for e in legs),
            path=path,
            status=status,
            origin_picks=origin_picks,
            legs=legs,
            solver=engine,
            pickups=pickups,
        )

    def reserve_edge(self, worker, leg, duration):
        # Reserve a contiguous, staffed gap. Opposite directions share a lane.
        key = tuple(sorted((leg["origin"], leg["target"])))
        occupied = self.bookings[key]
        after = worker.at
        for left, right in occupied:
            if right <= after:
                continue
            gap = work(worker.schedule, after, duration, continuous=True)
            require_feasible(gap, "No continuous shift window for a shared aisle")
            if gap[0][1] <= left:
                break
            after = max(after, right)
        span = work(worker.schedule, after, duration, continuous=True)
        require_feasible(span, "No continuous shift window for a shared aisle")
        occupied.append(span[0])
        occupied.sort()
        return span[0][0]

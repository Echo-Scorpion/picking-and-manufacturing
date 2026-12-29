"""Resolve static assignments and scheduled relocations without inventing slots."""

from collections import Counter, defaultdict
from random import Random
from .validation import array, choice, integer, label, record, require


class Storage:
    def __init__(self, raw, orders, check, proximity):
        locations = record(raw.get("locations"), "locations").copy()
        for sku, point in locations.items():
            label(sku, "location SKU")
            check(point, sku)
        mode = choice(
            raw.get("storage", "dedicated"), ("dedicated", "abc", "random", "chaotic"), "storage"
        )
        self.mode = mode
        self.seed = integer(raw.get("seed", 0), "seed")
        random = Random(self.seed)
        self.fixed_labor = integer(raw.get("move_labor_s", 0), "move_labor_s")
        counts = Counter(line["sku"] for o in orders for line in o["lines"])
        require(
            set(counts) <= locations.keys(),
            f"No location for {sorted(counts.keys() - locations.keys())}",
        )
        pools = record(raw.get("pools", {}), "pools")
        require(set(pools) <= locations.keys(), "Unknown SKU in slot pools")
        families = defaultdict(list)
        for sku in sorted(locations):
            families[label(pools.get(sku, "common"), "pool")].append(sku)
        if mode in ("abc", "random"):
            for skus in families.values():
                spots = sorted((locations[k] for k in skus), key=proximity)
                if mode == "abc":
                    skus.sort(key=lambda k: -counts[k])
                else:
                    random.shuffle(spots)
                locations.update(zip(skus, spots))
        bins = {}
        self.open_slots = self.closed_slots = 0
        for destination in array(raw.get("bins", []), "bins", nonempty="bins" in raw):
            record(destination, "bin", ("location", "pool", "slots", "closed"))
            point = destination.get("location")
            check(point, "bin")
            require(point not in bins, "Duplicate bin location")
            count = integer(destination.get("slots", 1), "bin.slots", 1)
            closed = destination.get("closed", False)
            require(type(closed) is bool, "bin.closed must be boolean")
            if closed:
                self.closed_slots += count
            else:
                self.open_slots += count
            bins[point] = (
                label(destination.get("pool", "common"), "bin.pool"),
                0 if closed else count,
            )
        require(mode != "chaotic" or bins, "Chaotic storage requires declared bins")
        self.bounded = bool(bins)
        occupancy = Counter()

        def vacant(sku, point):
            pool, size = bins.get(point, (None, 0))
            return pool == pools.get(sku, "common") and occupancy[point] < size

        for sku, point in locations.items():
            require(
                not bins or vacant(sku, point), f"No compatible vacant slot for {sku} at {point}"
            )
            occupancy[point] += 1
        self.locations = locations
        current = locations.copy()
        self.moves = array(raw.get("moves", []), "moves")
        for move in self.moves:
            record(move, "move", ("at_s", "sku", "location", "labor_s"))
            integer(move.get("at_s"), "move.at_s")
            integer(move.get("labor_s"), "move.labor_s")
            require(label(move.get("sku"), "move.sku") in locations, "Unknown moved SKU")
        self.moves.sort(key=lambda x: x["at_s"])
        seen = set()
        for move in self.moves:
            sku = move["sku"]
            instant = move["at_s"], sku
            require(instant not in seen, f"Multiple moves of {sku} at the same time")
            seen.add(instant)
            if "location" not in move:
                require(mode == "chaotic", "Specify a destination or choose chaotic storage")
                allowed = [p for p in sorted(bins) if p != current[sku] and vacant(sku, p)]
                require(allowed, f"No compatible vacant slot for {sku}")
                move["location"] = random.choice(allowed)
            dest = move["location"]
            check(dest, sku)
            source = current[sku]
            require(source != dest, f"{sku} is already in that slot")
            require(not bins or vacant(sku, dest), f"No compatible vacant slot for {sku} at {dest}")
            move["from"] = source
            occupancy[source] -= 1
            occupancy[dest] += 1
            current[sku] = dest
        self.points = set(locations.values()) | {m["location"] for m in self.moves}

    def at(self, now):
        if not self.moves:
            return self.locations
        positions = self.locations.copy()
        for move in self.moves:
            if move["at_s"] > now:
                break
            positions[move["sku"]] = move["location"]
        return positions

    def report(self, now):
        executed = [m for m in self.moves if m["at_s"] <= now]
        return dict(
            mode=self.mode,
            seed=self.seed,
            locations=self.at(now),
            moves=executed,
            pending_moves=len(self.moves) - len(executed),
            labor_s=self.fixed_labor + sum(m["labor_s"] for m in executed),
            closed_slots=self.closed_slots if self.bounded else None,
            free_slots=self.open_slots - len(self.locations) if self.bounded else None,
        )

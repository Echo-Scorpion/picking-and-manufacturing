"""Legal walking paths and optional, bounded tour solvers."""

from functools import cache
from heapq import heappop, heappush
from .solver_budget import DISABLED

from .validation import array, integer, label, record, require


class Network:
    def __init__(self, raw):
        record(raw, "network", ("depot", "nodes", "edges"))
        self.depot = label(raw.get("depot"), "network.depot")
        nodes = record(raw.get("nodes"), "network.nodes")
        require(self.depot in nodes, "Unknown depot")
        self.edges = {label(k, "node"): {} for k in nodes}
        self._shortest = {}
        for node, xy in nodes.items():
            require(isinstance(xy, list) and len(xy) == 2, f"Coordinates missing at {node}")
            for c in xy:
                integer(c, f"coordinate {node}", None)
        for link in array(raw.get("edges"), "network.edges"):
            require(isinstance(link, list) and len(link) in (3, 4), "Expected [from, to, metres]")
            a, b, distance = link[:3]
            label(a, "edge origin")
            label(b, "edge destination")
            require(a in nodes and b in nodes and a != b, f"Invalid edge {a} to {b}")
            integer(distance, "edge metres", 1)
            require(len(link) == 3 or link[3] == "one_way", "Specify one_way or omit direction")
            for x, y in [(a, b)] if len(link) == 4 else [(a, b), (b, a)]:
                require(y not in self.edges[x], f"Duplicate edge {x} to {y}")
                self.edges[x][y] = distance

    def path(self, source, target):
        if source not in self._shortest:
            settled = {}
            queue = [(0, (source,))]
            while queue:
                cost, path = heappop(queue)
                node = path[-1]
                if node in settled:
                    continue
                settled[node] = cost, path
                for neighbor, length in self.edges[node].items():
                    if neighbor not in settled:
                        heappush(queue, (cost + length, (*path, neighbor)))
            self._shortest[source] = settled
        require(target in self._shortest[source], f"No legal route from {source} to {target}")
        return self._shortest[source][target]

    def tour(self, stops, policy):
        depot = self.depot
        required = sorted(set(stops) - {depot})
        for stop in required:
            self.path(depot, stop)
            self.path(stop, depot)
        remaining, heuristic = required.copy(), [depot]
        while remaining:
            point = min(remaining, key=lambda n: self.path(heuristic[-1], n)[0])
            remaining.remove(point)
            heuristic.append(point)
        heuristic.append(depot)
        selected, engine, status = heuristic, "nearest", "feasible"
        if policy.route == "exact" and len(required) <= 10:
            selected = self._exact(tuple(required))
            engine, status = "dynamic programming", "optimal distance"
        elif policy.route == "exact":
            status = "fallback above 10 stops"
        elif policy.route == "ortools":
            candidate, status = self._ortools([depot, *required], policy.budget_ms)
            if candidate is not None:
                require(sorted(candidate[1:-1]) == required, "Route omitted a stop")
                if self._length(candidate) <= self._length(heuristic):
                    selected, engine = candidate, "OR-Tools"
                else:
                    status = "fallback to shorter nearest route"
        path = [depot]
        for a, b in zip(selected, selected[1:]):
            path.extend(self.path(a, b)[1][1:])
        return path, engine, status

    def _length(self, tour):
        return sum(self.path(a, b)[0] for a, b in zip(tour, tour[1:]))

    def _exact(self, required):
        @cache
        def solve(here, remaining):
            if not remaining:
                return self.path(here, self.depot)[0], (self.depot,)
            choices = []
            for i, node in enumerate(remaining):
                cost, sequence = solve(node, remaining[:i] + remaining[i + 1 :])
                choices.append((self.path(here, node)[0] + cost, (node, *sequence)))
            return min(choices)

        best = solve(self.depot, required)
        solve.cache_clear()
        return [self.depot, *best[1]]

    def _ortools(self, nodes, limit_ms):
        if reason := DISABLED.get():
            return None, "fallback, " + reason
        if len(nodes) == 1:
            return None, "depot only"
        if len(nodes) > 151:
            return None, "fallback above 150 stops"
        try:
            from ortools.constraint_solver import pywrapcp, routing_enums_pb2
        except (ImportError, OSError):
            return None, "fallback, OR-Tools unavailable"
        distance = [[self.path(a, b)[0] for b in nodes] for a in nodes]
        if max(map(max, distance)) * len(nodes) >= 2**62:
            return None, "fallback outside solver range"
        index = pywrapcp.RoutingIndexManager(len(nodes), 1, 0)
        model = pywrapcp.RoutingModel(index)
        callback = model.RegisterTransitCallback(
            lambda a, b: distance[index.IndexToNode(a)][index.IndexToNode(b)]
        )
        model.SetArcCostEvaluatorOfAllVehicles(callback)
        settings = pywrapcp.DefaultRoutingSearchParameters()
        settings.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        settings.time_limit.FromMilliseconds(limit_ms)
        solution = model.SolveWithParameters(settings)
        if not solution:
            return None, f"fallback, no solution (status {model.status()})"
        pos, output = model.Start(0), []
        while not model.IsEnd(pos):
            output.append(nodes[index.IndexToNode(pos)])
            pos = solution.Value(model.NextVar(pos))
        return [*output, nodes[0]], f"feasible (solver status {model.status()})"

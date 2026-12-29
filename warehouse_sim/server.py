"""Local, stateless planner. No remote service or file upload storage."""

import csv
import io
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from .catalog import SAMPLES, sample
from .cli import decode
from .evidence import review_handoffs
from .planning import search_groups, sensitivity, stress
from .solver_budget import evaluate
from .study import pair
from .trials import analyze_trials, template
from .validation import InputError, array, integer, record, require

ASSETS = {
    "/": ("index.html", "text/html"),
    "/planner.css": ("planner.css", "text/css"),
    "/planner.js": ("planner.js", "text/javascript"),
    "/charts.js": ("charts.js", "text/javascript"),
    "/editor.js": ("editor.js", "text/javascript"),
    "/experiments.js": ("experiments.js", "text/javascript"),
    "/handoffs.js": ("handoffs.js", "text/javascript"),
    "/elements.js": ("elements.js", "text/javascript"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}
CAPACITY = BoundedSemaphore(2)
MAX_BYTES = 2_000_000


def _browser_numbers(value, *, result=False):
    """Protect integer counts on input and after conversions. Derived means may be fractional."""
    if type(value) is int:
        require(abs(value) <= 2**53 - 1, "Number outside the planner's exact range")
    elif isinstance(value, float) and not result:
        raise InputError("Scenario values must use integer units")
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            _browser_numbers(item, result=result)


def _dispatch(path, body):
    record(body, "request")
    if path == "/api/parse":
        raw = body.get("raw")
        require(isinstance(raw, str), "Select a UTF-8 JSON file")
        value = record(decode(raw.lstrip("\ufeff")), "Imported JSON")
        if value.get("schema") == "warehouse.study.v1":
            value.pop("result", None)
        _browser_numbers(value)
        return value
    if path == "/api/trials":
        raw = body.get("csv")
        require(isinstance(raw, str), "Select a trial CSV")
        return analyze_trials(io.StringIO(raw.lstrip("\ufeff"), newline=""))
    case = record(body.get("scenario"), "scenario")
    count = len(array(case.get("orders"), "orders", nonempty=True))
    require(count <= 1000, "Open a smaller scenario in the planner (maximum 1,000 jobs)")
    if path == "/api/compare":
        return pair(case, body.get("plans"))
    if path == "/api/audit":
        return review_handoffs(case, body.get("evidence"))
    if path == "/api/search":
        return search_groups(
            case,
            layout=body.get("layout"),
            delay_s=body.get("delay_s", 2),
            limit=integer(body.get("limit", 256), "limit", 1, 512),
            idle_limit_s=body.get("idle_limit_s", 6),
        )
    if path == "/api/stress":
        require(count <= 80, "Use a smaller wave for interactive disruption testing")
        return stress(
            case, body.get("policy"), layout=body.get("layout"), delay_s=body.get("delay_s", 2)
        )
    if path == "/api/sweep":
        require(count <= 100, "Use 100 jobs or fewer for an interactive sweep")
        variable = body.get("variable", "bench_sort_s")
        return sensitivity(
            case,
            layout=body.get("layout"),
            variable=variable,
            values=range(12, 26) if variable == "cycle_s" else range(9),
        )
    if path == "/api/sequence":
        from .optimization import sequence

        return sequence(
            case,
            body.get("policy"),
            layout=body.get("layout"),
            budget_ms=1500,
            disruption=body.get("disruption"),
        )
    raise InputError("Unknown operation")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Requests can contain business information. Never log imported contents.
        pass

    def _send(self, status, payload, mime="application/json"):
        if mime == "application/json":
            payload = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        elif isinstance(payload, str):
            payload = payload.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "object-src 'none'; base-uri 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (ConnectionError, BrokenPipeError):
            pass

    def _local(self):
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        host = self.headers.get("Host")
        return host in hosts and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "Use the local planner address"})
        path = urlsplit(self.path).path
        if path in ASSETS:
            name, mime = ASSETS[path]
            return self._send(200, files("warehouse_sim").joinpath("web", name).read_bytes(), mime)
        if path == "/api/samples":
            return self._send(200, {key: sample(key) for key in SAMPLES})
        if path == "/trials.csv":
            return self._send(200, template(), "text/csv")
        if path == "/intervals.csv":
            return self._send(200, template(events=True), "text/csv")
        if path == "/handoffs.json":
            return self._send(200, sample("handoffs"))
        return self._send(404, {"error": "Unknown resource"})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            # Consume a bounded request before closing a rejected connection.
            # On Windows an unread body can reset the socket before the reply arrives.
            payload = self.rfile.read(size) if 0 < size <= MAX_BYTES else b""
            if not self._local():
                return self._send(403, {"error": "Use the local planner address"})
            if self.headers.get_content_type() != "application/json":
                return self._send(415, {"error": "Send JSON"})
            require(0 < size == len(payload), "Supply a complete JSON request under 2 MB")
            body = decode(payload.decode("utf-8-sig"))
            _browser_numbers(body)
            with CAPACITY:
                result = evaluate(self.path, body, _dispatch)
            _browser_numbers(result, result=True)
            self._send(200, result)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, csv.Error) as exc:
            self._send(400, {"error": str(exc)})


def create_server(port=0):
    return ThreadingHTTPServer(("127.0.0.1", integer(port, "port", 0, 65535)), Handler)


def serve(port=0, launch=False):
    with create_server(port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Kit readiness at {url}", flush=True)
        print("Press Ctrl+C to close the local planner.", flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

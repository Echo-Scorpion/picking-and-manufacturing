"""Bound interactive solver calls, including native library startup.

The core API can reuse imported solvers for offline analysis. The browser uses
a short-lived child with one native thread. No data goes on the command line.
"""

from contextvars import ContextVar
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
from subprocess import run
import sys

DISABLED = ContextVar("disabled_reason", default=None)
WALL_LIMIT_S = 8
_SCRIPT = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from warehouse_sim.solver_budget import worker; worker()"
)


def worker():
    from .server import _dispatch

    path, body = json.load(sys.stdin.buffer)
    try:
        result = _dispatch(path, body)
        response = {"result": result}
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
        response = {"error": str(error)}
    sys.stdout.buffer.write(json.dumps(response, allow_nan=False).encode())


def _wants_solver(path, body):
    if path == "/api/sequence":
        return True
    if path not in ("/api/compare", "/api/stress") or not isinstance(body, dict):
        return False
    plans = body.get("plans", []) if path == "/api/compare" else [body]
    return isinstance(plans, list) and any(
        isinstance(plan, dict)
        and isinstance(plan.get("policy"), dict)
        and plan["policy"].get("route") == "ortools"
        for plan in plans
    )


def evaluate(path, body, dispatch):
    if not _wants_solver(path, body) or find_spec("ortools") is None:
        return dispatch(path, body)
    try:
        child = run(
            [sys.executable, "-I", "-B", "-c", _SCRIPT, str(Path(__file__).parent.parent)],
            input=json.dumps([path, body]).encode(),
            capture_output=True,
            timeout=WALL_LIMIT_S,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"),
        )
        response = json.loads(child.stdout)
    except subprocess.TimeoutExpired:
        reason = f"Interactive solver exceeded {WALL_LIMIT_S} s wall limit"
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError):
        reason = "Optional solver unavailable in isolated process"
    else:
        if "error" in response:
            raise ValueError(response["error"])
        return response["result"]
    # Context-local to this request. Do not change global solver settings or
    # suppress future requests after a slow import.
    token = DISABLED.set(reason)
    try:
        return dispatch(path, body)
    finally:
        DISABLED.reset(token)

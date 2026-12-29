"""Reproduce the checked decision away from the source tree, with no index or network."""

import argparse
from email.parser import BytesParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from .package import ENTRY, LEGAL, NAME, RUNTIME, SOURCE, data
from warehouse_sim import __version__

PYTHON = Path(sys.executable)


def execute(root, *command, display=False):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "PYTHONSTARTUP"}
    }
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        PYTHONNOUSERSITE="1",
        PIP_NO_INDEX="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
    )
    p = subprocess.run(
        command, cwd=root, env=env, capture_output=True, encoding="utf-8", timeout=420
    )
    if display or p.returncode:
        print((p.stdout + p.stderr).strip(), flush=True)
    p.check_returncode()
    return p.stdout


def prove(root, cmd):
    demo = json.loads(execute(root, *cmd, "demo"))
    assert demo["current"]["labor_s"] == 176
    assert demo["decision"] == "meets modeled limits"
    proposed = demo["proposed"]
    assert (proposed["labor_s"], proposed["late"], proposed["starvation_s"]) == (152, [], 4)
    assert demo["stress"]["worst_labor_s"] == 154
    assert demo["stress"]["max_late"] == 0
    assert [r["starvation_s"] for r in demo["stress"]["cases"]] == [4, 6, 6, 6, 4, 4]
    assert demo["pairs_only"]["cases"][1]["late"] == ["J1"]
    named = json.loads(
        execute(root, *cmd, "run", "eight", "--layout", "Near slot", "--policy", "protected")
    )
    assert [len(trip["orders"]) for trip in named["trips"]] == [1, 1, 2, 2, 2]
    assert all(named[key] == value for key, value in proposed.items())
    audit = json.loads(execute(root, *cmd, "audit", "stock", "handoffs"))
    assert audit["basis"] == "reported" and audit["confirmed"] == ["K"]
    assert audit["jobs"][0]["lots"] == [{"sku": "Clip", "lot": "A", "qty": 16}]
    assert "start_s" not in audit["jobs"][0]
    stock = json.loads(execute(root, *cmd, "run", "stock"))
    flow = stock["jobs"][0]["material_flow"][0]
    assert stock["basis"] == "modeled"
    assert flow["at_release"]["eligible"] == 15 and flow["usable_at_start"] == 16
    rush = json.loads(execute(root, *cmd, "run", "rush", "--dispatch", "priority"))
    assert rush["finish_s"] == [22, 64, 46] and rush["late"] == ["J2"]
    recovery = json.loads(execute(root, *cmd, "run", "recovery", "--layout", "Move in flight"))
    assert (recovery["starvation_s"], recovery["walk_m"]) == (344, 36)
    assert recovery["stock"]["lots"][0]["issued"] == 16
    print(
        "Reproduced the 152-second plan, stress limits, rush, delivery audit and repick.",
        flush=True,
    )


def packaged_ui(root, cmd):
    proc = subprocess.Popen(
        [*cmd, "serve"],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=dict(os.environ, PYTHONUTF8="1"),
        encoding="utf-8",
    )
    try:
        from urllib.request import build_opener, ProxyHandler

        opener = build_opener(ProxyHandler({}))
        addr = proc.stdout.readline().strip().split()[-1]
        assert addr.startswith("http://127.0.0.1:")
        for path in (
            "",
            "planner.js",
            "charts.js",
            "editor.js",
            "elements.js",
            "experiments.js",
            "handoffs.js",
            "planner.css",
            "mark.svg",
            "api/samples",
            "trials.csv",
            "intervals.csv",
        ):
            with opener.open(addr + path, timeout=20) as reply:
                assert reply.status == 200 and reply.read()
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.communicate(timeout=20)
    print("Packaged planner served its page, assets and samples on loopback.", flush=True)


def install(root, wheel, source_root):
    env = root / "fresh interpreter"
    execute(root, PYTHON, "-m", "venv", "--without-pip", env)
    scripts = env / ("Scripts" if os.name == "nt" else "bin")
    exe = scripts / ("python.exe" if os.name == "nt" else "python")
    execute(
        root,
        PYTHON,
        "-m",
        "pip",
        "--python",
        exe,
        "install",
        "--no-deps",
        "--no-index",
        "--no-cache-dir",
        wheel,
        display=True,
    )
    execute(
        root,
        exe,
        "-I",
        "-B",
        "-c",
        "import sys, warehouse_sim as w; from pathlib import Path; "
        "assert Path(w.__file__).is_relative_to(sys.prefix); "
        "assert w.__version__ == '1.0.0'",
    )
    command = [exe, "-B", "-I", "-m", "warehouse_sim"]
    prove(root, command)
    packaged_ui(root, command)
    script = scripts / ("warehouse-sim.exe" if os.name == "nt" else "warehouse-sim")
    assert "eight" in json.loads(execute(root, script, "samples"))
    adapter = scripts / ("warehouse-case.exe" if os.name == "nt" else "warehouse-case")
    execute(source_root, PYTHON, "verify.py", "--run", adapter, display=True)


def check_members(path, expected, *, wheel=False):
    with ZipFile(path) as archive:
        entries = archive.namelist()
        if wheel:
            info = f"warehouse_kit_simulator-{__version__}.dist-info/"
            metadata_files = {
                info + name
                for name in ("METADATA", "WHEEL", "top_level.txt", "entry_points.txt", "RECORD")
            }
            if len(set(entries)) != len(entries) or not metadata_files.issubset(entries):
                raise ValueError("Missing or duplicate wheel metadata")
            metadata = BytesParser().parsebytes(archive.read(info + "METADATA"))
            if (
                metadata["Name"] != "warehouse-kit-simulator"
                or metadata["Version"] != __version__
                or metadata["License-Expression"] != "Apache-2.0"
                or sorted(metadata.get_all("License-File", [])) != sorted(LEGAL)
            ):
                raise ValueError("Wheel identity or licensing metadata does not match")
            expected = {**expected, **{info + "licenses/" + name: data(name) for name in LEGAL}}
            entries = [key for key in entries if key not in metadata_files]
        if sorted(entries) != sorted(expected):
            raise ValueError(f"Unexpected members in {path.name}")
        for key, content in expected.items():
            if archive.read(key) != content:
                raise ValueError(f"{path.name} differs from the selected source at {key}")


def check(directory, with_wheel=False):
    if not __debug__:
        raise RuntimeError("Run package checks with assertions enabled")
    folder = directory.resolve()
    names = {}
    for line in (folder / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ")
        if Path(name).name != name or name in names:
            raise ValueError("Invalid manifest")
        path = folder / name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Wrong package digest")
        names[name] = path
    selected = {name: data(name) for name in SOURCE}
    runtime = {name: selected[name] for name in RUNTIME}
    source_zip = names[NAME + ".zip"]
    app = names[NAME + ".pyz"]
    check_members(source_zip, {NAME + "/" + k: v for k, v in selected.items()})
    check_members(app, {"__main__.py": ENTRY, **runtime, **{p: selected[p] for p in LEGAL}})
    if with_wheel:
        (wheel,) = [p for p in names.values() if p.suffix == ".whl"]
        check_members(wheel, runtime, wheel=True)
    print(f"Matched {len(selected)} source and {len(runtime)} runtime files.", flush=True)
    with tempfile.TemporaryDirectory(prefix="new planner ") as tmp:
        clean = Path(tmp)
        with ZipFile(source_zip) as source:
            source.extractall(clean)
        root = clean / NAME
        print("Checking the clean source tree", flush=True)
        execute(root, PYTHON, "verify.py", display=True)
        execute(root, PYTHON, "verify.py", "--run", PYTHON, "app.py", display=True)
        execute(root, PYTHON, "-m", "unittest", "discover", "-s", "tests", display=True)
        execute(root, PYTHON, "-m", "tools.acceptance", display=True)
        clean_work = clean / "unrelated caller"
        clean_work.mkdir()
        cmd = [PYTHON, "-I", "-B", app]
        prove(clean_work, cmd)
        packaged_ui(clean_work, cmd)
        if with_wheel:
            install(clean_work, wheel, root)
    print("Local package checks passed.", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=Path("dist"))
    ap.add_argument("--wheel", action="store_true")
    args = ap.parse_args()
    check(args.output, args.wheel)

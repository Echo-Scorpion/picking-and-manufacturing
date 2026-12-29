"""Create a local source kit, offline application and (optionally) wheel by allowlist."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from warehouse_sim import __version__
from warehouse_sim.catalog import SAMPLES

ROOT = Path(__file__).resolve().parents[1]
NAME = "warehouse-kit-" + __version__
LEGAL = ("LICENSE", "NOTICE")
CASES = (
    "01-eight-orders",
    "02-slow-sort",
    "03-partial-cart",
    "04-three-way-tie",
    "05-duplicate-order",
    "06-repeated-stop",
)
MODULES = (
    "__init__",
    "__main__",
    "calendar",
    "catalog",
    "cli",
    "demo",
    "engine",
    "evidence",
    "observations",
    "history",
    "network",
    "optimization",
    "packet",
    "planning",
    "policies",
    "production",
    "routing",
    "scenario",
    "server",
    "solver_budget",
    "storage",
    "study",
    "supply",
    "trials",
    "validation",
)
WEB = (
    "index.html",
    "mark.svg",
    "planner.css",
    "planner.js",
    "charts.js",
    "editor.js",
    "elements.js",
    "handoffs.js",
    "experiments.js",
)
TESTS = (
    "callers",
    "evidence",
    "material",
    "packet",
    "planning",
    "recovery",
    "routes",
    "scenarios",
    "observations",
    "solver",
    "web",
    "invariants",
    "acceptance",
)
RUNTIME = (
    *(f"warehouse_sim/{part}.py" for part in MODULES),
    *(f"warehouse_sim/web/{asset}" for asset in WEB),
    *(f"warehouse_sim/samples/{name}.json" for name in (*SAMPLES, "handoffs")),
)
SOURCE = (
    *RUNTIME,
    *LEGAL,
    "app.py",
    "verify.py",
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "MANIFEST.in",
    "build-tools.txt",
    "SPEC.md",
    "pyproject.toml",
    "Start planner.cmd",
    *(f"examples/{case}/input.json" for case in CASES),
    *(f"expected/{case}.json" for case in CASES),
    "docs/guide.md",
    "docs/scenarios.md",
    "docs/evidence.md",
    "docs/verification.md",
    "tests/__init__.py",
    *(f"tests/test_{name}.py" for name in TESTS),
    "tools/__init__.py",
    "tools/check_browser.py",
    "tools/check_extras.py",
    "tools/package.py",
    "tools/acceptance.py",
    "tools/check_package.py",
    ".gitattributes",
    ".gitignore",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md",
    ".github/pull_request_template.md",
    ".github/workflows/checks.yml",
)
ENTRY = b"""import sys
from warehouse_sim.cli import main

if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.argv.extend(["serve", "--open"])
    raise SystemExit(main())
"""


def data(name):
    path = ROOT / name
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError(f"Missing or indirect package member {name}")
    content = path.read_bytes()
    value = content.decode("utf-8")
    # The distributed examples are entirely fictional. Never ship checkout paths.
    if str(ROOT) in value or ROOT.as_posix() in value or ROOT.as_uri() in value:
        raise ValueError(f"Local checkout reference in {name}")
    if name.endswith(".cmd"):
        return value.replace("\r\n", "\n").replace("\n", "\r\n").encode()
    return content.replace(b"\r\n", b"\n")


def archive(path, members):
    with ZipFile(path, "w") as out:
        for name, content in sorted(members.items()):
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, content, compress_type=ZIP_DEFLATED)
    with ZipFile(path) as check:
        if check.testzip() is not None or set(check.namelist()) != set(members):
            raise ValueError("Archive verification failed")


def wheel(dest):
    with tempfile.TemporaryDirectory(prefix="wheel source ") as tmp:
        stage = Path(tmp)
        for name in (*RUNTIME, *LEGAL, "README.md", "pyproject.toml"):
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data(name))
        cmd = [
            sys.executable,
            "-m",
            "build",
            "--no-isolation",
            "--wheel",
            "--outdir",
            str(dest),
            str(stage),
        ]
        child = subprocess.run(
            cmd,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1767225600"),
            capture_output=True,
            text=True,
        )
        if child.returncode:
            raise RuntimeError(child.stdout + child.stderr)
    path = next(dest.glob("*.whl"))
    with ZipFile(path) as result:
        modules = [n for n in result.namelist() if ".dist-info/" not in n]
        if sorted(modules) != sorted(RUNTIME) or result.testzip():
            raise ValueError("Unexpected wheel contents")
    return path


def build(output, include_wheel=False):
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="kit stage ", dir=output) as tmp:
        folder = Path(tmp)
        source = folder / (NAME + ".zip")
        app = folder / (NAME + ".pyz")
        archive(source, {NAME + "/" + name: data(name) for name in SOURCE})
        archive(app, {"__main__.py": ENTRY, **{name: data(name) for name in (*RUNTIME, *LEGAL)}})
        outputs = [source, app]
        if include_wheel:
            outputs.append(wheel(folder))
        sums = folder / "SHA256SUMS.txt"
        sums.write_text(
            "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in outputs),
            encoding="ascii",
            newline="\n",
        )
        for p in [*outputs, sums]:
            target = output / p.name
            if target.is_symlink():
                raise ValueError("Refusing an indirect output path")
            p.replace(target)
            print(f"Built {target.name} ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("dist"))
    parser.add_argument("--wheel", action="store_true", help="Also build the pure Python wheel")
    args = parser.parse_args()
    build(args.output, args.wheel)

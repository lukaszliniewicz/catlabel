"""Portable checks with an explicit, diagnostic-specific migration baseline."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import signal
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCOPE = ["catlabel", "launcher.py", "tools", "tests", "typings"]
BASELINE = ROOT / "checks" / "debt.json"
AUDIT_EXCEPTIONS = ROOT / "checks" / "audit-exceptions.json"


def fingerprint(record: dict[str, Any]) -> str:
    """Positions intentionally remain exact: moving existing debt needs review."""
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


def compare_debt(
    current: list[dict[str, Any]], allowed: list[dict[str, Any]]
) -> tuple[list[str], int]:
    actual = Counter(fingerprint(record) for record in current)
    previous = Counter(fingerprint(record) for record in allowed)
    additions = list((actual - previous).elements())
    resolved = sum((previous - actual).values())
    return additions, resolved


def check_environment() -> dict[str, str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = str(ROOT)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    return env


def run(command: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=check_environment(),
        text=True,
        capture_output=True,
        check=False,
    )


def run_live(
    command: list[str], cwd: Path, *, timeout: float, **extra_environment: str
) -> bool:
    """Stream output, so that a hung command shows where it stopped."""
    sys.stdout.flush()
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=check_environment() | extra_environment,
        start_new_session=os.name != "nt",
    )
    try:
        return process.wait(timeout) == 0
    except subprocess.TimeoutExpired:
        print(f"Stopped after {timeout:.0f} s: {command}", file=sys.stderr, flush=True)
        return False
    finally:
        if process.poll() is None:
            stop_process_tree(process)


def stop_process_tree(process: subprocess.Popen[bytes]) -> None:
    """Stop a command together with the servers and browsers that it started."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def tool_json(command: list[str], cwd: Path = ROOT) -> Any:
    result = run(command, cwd)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Checker failed: {command}\n{result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Checker did not produce JSON: {command}\n{result.stderr or result.stdout}"
        ) from exc


def relative(path: str) -> str:
    return Path(path).resolve().relative_to(ROOT).as_posix()


def collect_static(*, typing: bool = True) -> dict[str, list[dict[str, Any]]]:
    python = sys.executable
    findings: dict[str, list[dict[str, Any]]] = {}
    findings["ruff"] = [
        {
            "path": relative(item["filename"]),
            "rule": item["code"],
            "message": item["message"],
            "line": item["location"]["row"],
            "column": item["location"]["column"],
        }
        for item in tool_json(
            [python, "-m", "ruff", "check", "--output-format=json", *SCOPE]
        )
    ]
    formatted = run([python, "-m", "ruff", "format", "--check", *SCOPE])
    if formatted.returncode not in (0, 1):
        raise RuntimeError(formatted.stderr)
    findings["format"] = []
    for line in (formatted.stdout + formatted.stderr).splitlines():
        if line.startswith("Would reformat: "):
            path = line.removeprefix("Would reformat: ")
            source = (ROOT / path).read_text(encoding="utf-8")
            findings["format"].append(
                {
                    "path": Path(path).as_posix(),
                    "sha256": hashlib.sha256(source.encode()).hexdigest(),
                }
            )
    if formatted.returncode == 1 and not findings["format"]:
        raise RuntimeError("Formatter failed without recognizable diagnostics")
    if typing:
        payload = tool_json(
            [python, "-m", "basedpyright", "--outputjson", "--project", str(ROOT)]
        )
        if "generalDiagnostics" not in payload:
            raise RuntimeError("basedpyright output lacks diagnostics")
        findings["typing"] = [
            {
                "path": relative(item["file"]),
                "rule": item.get("rule", "unknown"),
                "message": item["message"],
                "severity": item["severity"],
                "line": item["range"]["start"]["line"] + 1,
                "column": item["range"]["start"]["character"] + 1,
            }
            for item in payload["generalDiagnostics"]
        ]
    frontend = ROOT / "frontend"
    node = "node"
    frontend_types = run(
        [node, "node_modules/typescript/bin/tsc", "--project", "tsconfig.json"],
        frontend,
    )
    if frontend_types.returncode:
        raise RuntimeError(frontend_types.stdout + frontend_types.stderr)
    findings["frontend-typing"] = []
    findings["react"] = [
        {
            "path": relative(file["filePath"]),
            "rule": item["ruleId"],
            "message": item["message"],
            "severity": item["severity"],
            "line": item["line"],
            "column": item["column"],
        }
        for file in tool_json(
            [
                node,
                "node_modules/eslint/bin/eslint.js",
                "src",
                "*.config.js",
                "--format=json",
            ],
            frontend,
        )
        for item in file["messages"]
    ]
    for mode, extra in (("knip", []), ("knip-production", ["--production"])):
        payload = tool_json(
            [node, "node_modules/knip/bin/knip.js", "--reporter=json", *extra], frontend
        )
        if "issues" not in payload:
            raise RuntimeError("Knip output lacks issues")
        findings[mode] = []
        findings[mode].extend(
            {"path": path, "kind": "unused-file"} for path in payload.get("files", [])
        )
        for issue in payload["issues"]:
            for kind, entries in issue.items():
                if kind == "file":
                    continue
                for entry in entries:
                    findings[mode].append(
                        {"path": issue["file"], "kind": kind, "entry": entry}
                    )
    from tools.import_graph import build_graph

    graph = build_graph(ROOT)
    findings["python-cycles"] = [
        {"modules": modules} for modules in graph["full_cycles"]
    ]
    if graph["import_time_cycles"]:
        raise RuntimeError(f"Import-time cycles: {graph['import_time_cycles']}")
    contracts = run(["lint-imports", "--config", "pyproject.toml", "--no-cache"])
    if contracts.returncode:
        raise RuntimeError(contracts.stdout + contracts.stderr)
    findings["import-contracts"] = []
    unused_python = run([python, "-m", "vulture", *SCOPE, "--min-confidence", "80"])
    if unused_python.returncode not in (0, 3):
        raise RuntimeError(unused_python.stdout + unused_python.stderr)
    print(
        "Vulture advisory:",
        unused_python.stdout.strip() or "no candidates at confidence >=80%",
    )
    findings["frontend-cycles"] = [
        {"modules": sorted(modules)}
        for modules in tool_json(
            [
                node,
                "node_modules/madge/bin/cli.js",
                "--circular",
                "--json",
                "--extensions",
                "js,jsx,ts",
                "src",
            ],
            frontend,
        )
    ]
    return findings


def check_versions() -> None:
    import tomllib

    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    for requirement in config["dependency-groups"]["dev"]:
        name, expected = requirement.split("==")
        if importlib.metadata.version(name) != expected:
            raise RuntimeError(
                f"Install requirements-dev.lock: {name} must be {expected}"
            )
    if sys.version_info[:2] != (3, 11):
        raise RuntimeError("Checks require the declared Python 3.11 environment")
    node_version = run(["node", "--version"]).stdout.strip().removeprefix("v")
    npm = "npm.cmd" if os.name == "nt" else "npm"
    npm_version = run([npm, "--version"]).stdout.strip()
    node_parts = tuple(int(part) for part in node_version.split("."))
    npm_parts = tuple(int(part) for part in npm_version.split("."))
    if node_parts < (24, 18, 0) or node_parts >= (25,):
        raise RuntimeError("Checks require Node >=24.18.0 <25")
    if npm_parts < (11, 16, 0) or npm_parts >= (12,):
        raise RuntimeError("Checks require npm >=11.16.0 <12")
    print(
        f"Environment: Python {sys.version.split()[0]}, Node {node_version}, npm {npm_version}"
    )


def collect_audits() -> dict[str, list[dict[str, Any]]]:
    payload = tool_json(
        [sys.executable, "-m", "pip_audit", "--local", "--strict", "--format=json"]
    )
    python: list[dict[str, Any]] = []
    for package in payload["dependencies"]:
        if package.get("skip_reason"):
            raise RuntimeError(f"Python audit skipped {package['name']}")
        for advisory in package["vulns"]:
            python.append(
                {
                    "package": package["name"],
                    "version": package["version"],
                    "id": advisory["id"],
                    "aliases": advisory["aliases"],
                }
            )
    npm = "npm.cmd" if os.name == "nt" else "npm"
    payload = tool_json([npm, "audit", "--json"], ROOT / "frontend")
    if "vulnerabilities" not in payload or "error" in payload:
        raise RuntimeError("npm audit failed to collect advisories")
    npm_findings: list[dict[str, Any]] = []
    locked = json.loads(
        (ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8")
    )["packages"]
    for package, info in payload["vulnerabilities"].items():
        versions = sorted({locked[node]["version"] for node in info["nodes"]})
        advisories: list[dict[str, Any] | str] = info["via"]
        for advisory in advisories:
            # A string names another vulnerable package, which has its own entry.
            if isinstance(advisory, dict):
                npm_findings.append(
                    {
                        "package": package,
                        "versions": versions,
                        "id": advisory["url"].rsplit("/", 1)[-1],
                        "severity": advisory["severity"],
                        "range": advisory["range"],
                    }
                )
    return {"python-advisories": python, "npm-advisories": npm_findings}


def review_audits(
    current: dict[str, list[dict[str, Any]]],
    exceptions: list[dict[str, Any]],
    today: date,
) -> list[str]:
    """Describe every advisory or exception that needs attention."""
    problems: list[str] = []
    unused: set[tuple[str, str, str]] = set()
    for entry in exceptions:
        name = f"Exception for {entry['package']} {entry['id']}"
        key = (entry["tool"], entry["package"], entry["id"])
        if key in unused:
            problems.append(f"{name} is listed twice")
        unused.add(key)
        if not entry["owner"] or not entry["reason"]:
            problems.append(f"{name} needs an owner and a reason")
        if date.fromisoformat(entry["expires"]) < today:
            problems.append(f"{name} expired on {entry['expires']}")
    reviewed = frozenset(unused)
    for tool, findings in current.items():
        for finding in findings:
            names = {finding["id"], *finding.get("aliases", [])}
            matches = {(tool, finding["package"], name) for name in names} & reviewed
            if not matches:
                problems.append(f"New advisory: {json.dumps(finding, sort_keys=True)}")
            unused -= matches
    problems.extend(
        f"Exception for {package} {identifier} matches nothing; remove it"
        for _, package, identifier in sorted(unused)
    )
    return problems


def write_report(path: Path | None, current: dict[str, list[dict[str, Any]]]) -> None:
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")


def audit(report: Path | None) -> bool:
    current = collect_audits()
    write_report(report, current)
    problems = review_audits(
        current, json.loads(AUDIT_EXCEPTIONS.read_text(encoding="utf-8")), date.today()
    )
    for tool, findings in current.items():
        print(f"{tool}: {len(findings)} current")
    for problem in problems:
        print(problem)
    return not problems


def backend_tests(scratch: Path, pattern: str, **extra_environment: str) -> bool:
    command = [sys.executable, "-m", "unittest", "discover", "-v"]
    command += ["-s", str(ROOT / "tests"), "-t", str(ROOT), "-p", pattern]
    return run_live(command, scratch, timeout=600, **extra_environment)


def test_and_build(lane: str) -> bool:
    npm = "npm.cmd" if os.name == "nt" else "npm"
    frontend = ROOT / "frontend"
    passed = True
    with tempfile.TemporaryDirectory(prefix="catlabel-check-") as directory:
        scratch = Path(directory)
        if lane in ("fast", "full"):
            passed = backend_tests(scratch, "test*.py")
            passed = (
                run_live([npm, "run", "test"], frontend, timeout=300, CI="1") and passed
            )
        if lane in ("full", "browser"):
            build = scratch / "frontend"
            command = [npm, "run", "build", "--", "--outDir", str(build)]
            passed = run_live(command, frontend, timeout=300) and passed
            if lane == "browser" and passed:
                passed = backend_tests(
                    scratch, "browser_*.py", CATLABEL_FRONTEND_DIR=str(build)
                )
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lane",
        choices=["static", "fast", "full", "browser", "audit"],
        default="full",
    )
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="Explicit reviewed migration only; never CI",
    )
    parser.add_argument(
        "--without-typing",
        action="store_true",
        help="Native matrix lane; Linux owns the typing gate",
    )
    parser.add_argument(
        "--report", type=Path, help="Write complete uncapped current diagnostics"
    )
    args = parser.parse_args()
    if args.write_baseline and args.lane in ("audit", "browser"):
        parser.error("--write-baseline applies only to static diagnostics")
    try:
        check_versions()
        if args.lane == "audit":
            return 0 if audit(args.report) else 1
        if args.lane == "browser":
            return 0 if test_and_build(args.lane) else 1
        generated = run([sys.executable, "-m", "tools.sync_dependencies", "--check"])
        if generated.returncode:
            raise RuntimeError(generated.stdout + generated.stderr)
        document_contract = run(
            [sys.executable, "-m", "tools.sync_document_contract", "--check"]
        )
        if document_contract.returncode:
            raise RuntimeError(document_contract.stdout + document_contract.stderr)
        public_docs = run([sys.executable, "-m", "tools.check_docs"])
        if public_docs.returncode:
            details = (public_docs.stdout + public_docs.stderr).strip()
            raise RuntimeError(details or "Public documentation check failed")
        current = collect_static(typing=not args.without_typing)
        write_report(args.report, current)
        if args.write_baseline:
            if args.without_typing or os.environ.get("CI"):
                raise RuntimeError(
                    "Baseline writes require a complete local Linux review"
                )
            if sys.platform != "linux":
                raise RuntimeError(
                    "Capture the shared baseline in the Linux check environment"
                )
            BASELINE.parent.mkdir(parents=True, exist_ok=True)
            BASELINE.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
            print(
                "Wrote diagnostic-specific baseline; review its diff before committing."
            )
        allowed = json.loads(BASELINE.read_text(encoding="utf-8"))
        passed = True
        for tool, records in current.items():
            added, resolved = compare_debt(records, allowed.get(tool, []))
            print(
                f"{tool}: {len(records)} current, {len(added)} new, {resolved} resolved"
            )
            for record in added:
                print(record)
            passed = not added and passed
        if args.lane in ("fast", "full"):
            passed = test_and_build(args.lane) and passed
        return 0 if passed else 1
    except (
        OSError,
        RuntimeError,
        ValueError,
        importlib.metadata.PackageNotFoundError,
    ) as exc:
        print(f"Checks failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Install, start, update and roll back with a built launcher, on disposable data."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from .check import stop_process_tree

START_SECONDS = 180
# A proxy for the internet cannot reach this computer.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _run(launcher: Path, root: Path, *options: str) -> None:
    print(f"\n== {launcher.name} {' '.join(options)}", flush=True)
    command = [str(launcher), "--installation-root", str(root), *options]
    subprocess.run([*command, "--setup-only"], env=_environment(root), check=True)


def _environment(root: Path, port: int = 8000) -> dict[str, str]:
    return os.environ | {
        "CATLABEL_DATA_DIR": str(root / "data"),
        "CATLABEL_PORT": str(port),
    }


def _expect_active(root: Path, digest: str, *addons: str) -> None:
    active = json.loads((root / "active.json").read_text("utf-8"))["active"]
    if active != digest:
        raise RuntimeError(f"Release {active} is in use instead of {digest}.")
    releases = root / ".releases"
    slot = next(path for path in releases.iterdir() if digest.startswith(path.name))
    state = slot / ".bootstrap-state"
    chosen = {path.name for path in state.glob(".*-enabled")}
    if chosen != set(addons):
        raise RuntimeError(f"The add-ons are {sorted(chosen)}, not {sorted(addons)}.")


def _start_and_quit(launcher: Path, root: Path) -> None:
    print(f"\n== {launcher.name} starts CatLabel", flush=True)
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    command = [str(launcher), "--installation-root", str(root)]
    process = subprocess.Popen(
        command, env=_environment(root, port), start_new_session=os.name != "nt"
    )
    deadline = time.monotonic() + START_SECONDS
    try:
        while True:
            try:
                _request(port, "/api/health")
                break
            except OSError:
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("CatLabel did not start.") from None
                time.sleep(0.5)
        _request(port, "/api/quit", method="POST")
        if process.wait(timeout=60) != 0:
            raise RuntimeError(f"CatLabel stopped with code {process.returncode}.")
    finally:
        if process.poll() is None:
            stop_process_tree(process)


def _request(port: int, path: str, method: str = "GET") -> bytes:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        headers={"X-CatLabel-Client": "1"},
        method=method,
    )
    with _opener.open(request, timeout=10) as response:
        return response.read()


def rehearse(launcher: Path, digest: str, previous: Path) -> None:
    previous_digest = Path(f"{previous}.sha256").read_text("ascii").strip()
    everything = (".headless-enabled", ".mcp-enabled")
    with tempfile.TemporaryDirectory(
        prefix="catlabel-release-", ignore_cleanup_errors=True
    ) as directory:
        fresh = Path(directory) / "fresh"
        _run(launcher, fresh)
        _expect_active(fresh, digest, *everything)
        _start_and_quit(launcher, fresh)

        updated = Path(directory) / "updated"
        artifact = ("--artifact", str(previous), "--sha256", previous_digest)
        _run(launcher, updated, *artifact, "--install-headless", "--skip-mcp")
        _expect_active(updated, previous_digest, ".headless-enabled")
        _run(launcher, updated, "--update-bundled")
        _expect_active(updated, digest, ".headless-enabled")
        _run(launcher, updated, "--rollback")
        _expect_active(updated, previous_digest, ".headless-enabled")
        _run(launcher, updated, "--update-bundled")
        _expect_active(updated, digest, ".headless-enabled")
        _start_and_quit(launcher, updated)
    print("\nInstallation, start, update and rollback work.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument(
        "--previous", type=Path, required=True, help="ZIP of the published release"
    )
    arguments = parser.parse_args()
    rehearse(
        arguments.launcher.resolve(),
        arguments.archive_sha256,
        arguments.previous.resolve(),
    )


if __name__ == "__main__":
    main()

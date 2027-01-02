"""Launch a local installation or explicitly promote a selected release artifact."""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from catlabel.core.release_artifacts import ReleaseManifest, read_archive_manifest
from catlabel.core.release_slots import (
    DamagedReleaseError,
    InstalledRelease,
    activate_artifact,
    load_active,
    rollback,
)
from catlabel.core.runtime_lease import RuntimeBusyError

BOOTSTRAP_FLAGS = (
    "--setup-only",
    "--install-headless",
    "--skip-headless",
    "--install-ai",
    "--skip-ai",
    "--install-mcp",
    "--skip-mcp",
    "--repair",
    "--diagnose",
)
ADDON_MARKERS = (".ai-enabled", ".headless-enabled", ".mcp-enabled")
DECLINED_RELEASE = ".declined-release"
MCP_TIMEOUT_SECONDS = 60


def launcher_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _bootstrap_command(target_dir: Path, options: Sequence[str]) -> list[str]:
    if platform.system() == "Windows":
        script = target_dir / "run.ps1"
        command = [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
        ]
    else:
        script = target_dir / "run.sh"
        command = ["bash", str(script)]
    if not script.is_file():
        raise FileNotFoundError(f"Bootstrap script is missing: {script}")
    return [*command, *options]


def _runtime_environment(data_directory: Path) -> str:
    ai = (data_directory / ".ai-enabled").is_file()
    mcp = (data_directory / ".mcp-enabled").is_file()
    headless = (data_directory / ".headless-enabled").is_file() or mcp
    if ai:
        if mcp:
            return "ai-mcp-headless"
        return "ai-headless" if headless else "ai"
    if mcp:
        return "mcp-headless"
    return "headless" if headless else "default"


def _bootstrap_state_directory(data_directory: Path, target_dir: Path) -> Path:
    if (target_dir / "release-manifest.json").is_file():
        return target_dir / ".bootstrap-state"
    return data_directory


def _has_legacy_selection(data_directory: Path) -> bool:
    if any((data_directory / marker).is_file() for marker in ADDON_MARKERS):
        return True
    return any(path.is_file() for path in data_directory.glob("bootstrap-*.sha256"))


def _browsers_path(data_directory: Path, target_dir: Path) -> str:
    """All releases share one folder for Chromium, but older ones kept it to themselves."""
    package = "site-packages/playwright/driver/package/.local-browsers"
    environments = target_dir / ".pixi" / "envs"
    if (target_dir / "release-manifest.json").is_file() and any(
        next(environments.glob(f"*/{library}/{package}"), None) is not None
        for library in ("lib/python*", "Lib")
    ):
        return "0"  # Playwright's word for a folder inside its own package.
    return str(data_directory / "playwright-browsers")


def _child_environment(data_directory: Path, target_dir: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment["CATLABEL_DATA_DIR"] = str(data_directory)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PLAYWRIGHT_BROWSERS_PATH"] = _browsers_path(data_directory, target_dir)
    bootstrap_state = _bootstrap_state_directory(data_directory, target_dir)
    if (target_dir / "release-manifest.json").is_file():
        environment["CATLABEL_BOOTSTRAP_STATE_DIR"] = str(bootstrap_state)
    if (bootstrap_state / ".mcp-enabled").is_file():
        environment["CATLABEL_MCP_ENABLED"] = "1"
    else:
        environment.pop("CATLABEL_MCP_ENABLED", None)
    if getattr(sys, "frozen", False) and platform.system() == "Linux":
        original_library_path = environment.get("LD_LIBRARY_PATH_ORIG")
        if original_library_path:
            environment["LD_LIBRARY_PATH"] = original_library_path
        else:
            environment.pop("LD_LIBRARY_PATH", None)
    if platform.system() == "Windows":
        # Python intermediates bypass PowerShell 7's Windows PowerShell path cleanup.
        # Let Windows PowerShell reconstruct its own compatible module search path.
        for key in list(environment):
            if key.casefold() == "psmodulepath":
                environment.pop(key)
    environment.setdefault("LITELLM_MODE", "PROD")
    environment.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    return environment


def _run_mcp_command(
    target_dir: Path,
    data_directory: Path,
    command: str,
    port: int,
    output: Path | None,
) -> int:
    state_directory = _bootstrap_state_directory(data_directory, target_dir)
    if not (state_directory / ".mcp-enabled").is_file():
        print(
            "The MCP add-on is not enabled for this installation. Enable it with --install-mcp first.",
            file=sys.stderr,
        )
        return 1

    executable = target_dir / ".pixi" / "envs" / _runtime_environment(state_directory)
    if platform.system() == "Windows":
        executable = executable / "python.exe"
    else:
        executable = executable / "bin" / "python"
    if not executable.is_file():
        print(
            f"The selected installation's MCP runtime is missing: {executable}",
            file=sys.stderr,
        )
        return 1

    arguments = [
        str(executable),
        "-m",
        "catlabel.mcp",
        command,
        "--port",
        str(port),
    ]
    if command == "config" and output is not None:
        arguments.extend(["--output", str(output.expanduser().resolve())])

    environment = _child_environment(data_directory, target_dir)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        arguments,
        cwd=target_dir,
        env=environment,
        timeout=MCP_TIMEOUT_SECONDS,
        check=False,
    )
    return result.returncode


def prepare_release(
    target_dir: Path,
    data_directory: Path,
    options: Sequence[str],
    addons_from: Path,
) -> None:
    """Set up a release with the add-ons that are chosen in another place."""
    state = target_dir / ".bootstrap-state"
    state.mkdir(exist_ok=True)
    if addons_from != state:
        for marker in ADDON_MARKERS:
            if (addons_from / marker).is_file():
                (state / marker).write_text("1\n", encoding="ascii")
            else:
                (state / marker).unlink(missing_ok=True)
    command = _bootstrap_command(target_dir, [*options, "--setup-only"])
    subprocess.run(
        command,
        cwd=target_dir,
        env=_child_environment(data_directory, target_dir),
        check=True,
    )


def probe_release(
    target_dir: Path,
    data_directory: Path,
    manifest: ReleaseManifest,
    probe_data: Path,
) -> None:
    environment_name = _runtime_environment(target_dir / ".bootstrap-state")
    executable = target_dir / ".pixi" / "envs" / environment_name
    executable = (
        executable / "python.exe"
        if platform.system() == "Windows"
        else executable / "bin" / "python"
    )
    environment = _child_environment(data_directory, target_dir)
    environment["CATLABEL_DATA_DIR"] = str(probe_data)
    # Run only the selected slot's modules; an inherited checkout must not shadow them.
    environment.pop("PYTHONPATH", None)
    subprocess.run(
        [
            str(executable),
            "-m",
            "tools.probe_release",
            "--root",
            str(target_dir),
            "--data-directory",
            str(probe_data),
            "--release-id",
            manifest.release_id,
            "--source-commit",
            manifest.source_commit,
            "--frontend-sha256",
            manifest.frontend_sha256,
        ],
        cwd=target_dir,
        env=environment,
        check=True,
        timeout=90,
    )


def run_app(target_dir: Path, data_directory: Path, options: Sequence[str] = ()) -> int:
    process: subprocess.Popen[bytes] | None = None
    try:
        process = subprocess.Popen(
            _bootstrap_command(target_dir, options),
            cwd=target_dir,
            env=_child_environment(data_directory, target_dir),
        )
        return process.wait()
    except KeyboardInterrupt:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        return 130
    except (OSError, subprocess.SubprocessError) as error:
        print(f"CatLabel could not start: {error}", file=sys.stderr)
        return 1


def _data_directory(root: Path, supplied: Path | None) -> Path:
    if supplied is None:
        configured = os.environ.get("CATLABEL_DATA_DIR")
        if configured is not None:
            supplied = Path(configured).expanduser()
        else:
            legacy = root / "catlabel" / "data"
            supplied = legacy if (legacy / "catlabel.db").is_file() else root / "data"
    supplied = supplied.expanduser()
    if not supplied.is_absolute():
        raise ValueError("Data directory must be an absolute path")
    return supplied.resolve()


def _bundled_artifact(root: Path) -> tuple[Path, str] | None:
    bundle_root = Path(getattr(sys, "_MEIPASS", root))
    archive = bundle_root / "CatLabel-release.zip"
    checksum = archive.with_suffix(".zip.sha256")
    if archive.is_file() and checksum.is_file():
        return archive, checksum.read_text(encoding="ascii").strip()
    return None


def _source_directory(root: Path) -> Path | None:
    has_script = (root / "run.sh").is_file() or (root / "run.ps1").is_file()
    return root if has_script else None


def _notify(message: str) -> None:
    """Say it on the desktop, for an AppImage that was opened without a terminal."""
    with suppress(OSError, subprocess.SubprocessError):
        command = ["notify-send", "--app-name=CatLabel", "CatLabel", message]
        subprocess.run(command, check=False, timeout=5, stderr=subprocess.DEVNULL)


def _wants_bundled_release(
    root: Path, bundled: tuple[Path, str], current: InstalledRelease
) -> bool:
    """Ask once whether to switch to the release inside this launcher."""
    archive, digest = bundled
    if digest == current.archive_sha256:
        return False
    try:
        name = read_archive_manifest(archive).release_id
    except (
        Exception
    ) as error:  # An offer must not keep the accepted release from starting.
        print(f"The release in this launcher cannot be read: {error}", file=sys.stderr)
        return False
    found = (
        f"This launcher contains CatLabel {name}. "
        f"CatLabel {current.manifest.release_id} is in use."
    )
    advice = "Start the launcher with --update-bundled to switch."
    print(found)
    declined = root / DECLINED_RELEASE
    asked = declined.is_file() and declined.read_text("ascii").strip() == digest
    has_terminal = sys.stdin is not None and sys.stdin.isatty()
    if not asked and not has_terminal and platform.system() == "Linux":
        _notify(f"{found} {advice}")
    elif not asked and has_terminal:
        answer = ""
        with suppress(EOFError):
            answer = input("Switch to it now? Your designs are kept. [y/N] ")
        if answer.strip().lower() in {"y", "yes"}:
            return True
        declined.write_text(digest + "\n", encoding="ascii")
    print(advice)
    return False


def _install(
    root: Path,
    data_directory: Path,
    selected: tuple[Path, str],
    setup_options: Sequence[str],
    addons_from: Path,
) -> InstalledRelease:
    archive, digest = selected
    earlier_addons: dict[Path, bool] = {}

    def prepare(slot: Path) -> None:
        state = slot / ".bootstrap-state"
        if state.is_dir():
            earlier_addons.update(
                {state / name: (state / name).is_file() for name in ADDON_MARKERS}
            )
        prepare_release(slot, data_directory, setup_options, addons_from)

    try:
        return activate_artifact(
            root,
            data_directory,
            archive.resolve(),
            digest,
            prepare,
            lambda slot, manifest, probe_data: probe_release(
                slot, data_directory, manifest, probe_data
            ),
        )
    except BaseException:
        # A release that was installed before stays ready for a rollback as it was.
        for marker, was_chosen in earlier_addons.items():
            if was_chosen:
                marker.write_text("1\n", encoding="ascii")
            else:
                marker.unlink(missing_ok=True)
        raise


def _install_with_default_addon(
    root: Path,
    data_directory: Path,
    selected: tuple[Path, str],
    setup_options: Sequence[str],
) -> InstalledRelease:
    """Install with the add-on for AI agents, which CatLabel can do without."""
    with_addon = [*setup_options, "--install-mcp"]
    try:
        return _install(root, data_directory, selected, with_addon, data_directory)
    except subprocess.SubprocessError as error:
        print(
            f"The add-on for AI agents and previews could not be set up: {error}\n"
            "Installing CatLabel without it.",
            file=sys.stderr,
        )
    installed = _install(root, data_directory, selected, setup_options, data_directory)
    print("You can add it later with --install-mcp.")
    return installed


def _parse_arguments(
    argv: Sequence[str] | None,
) -> tuple[argparse.Namespace, str | None, int, list[str]]:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation-root", type=Path)
    parser.add_argument("--data-directory", type=Path)
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--update-bundled", action="store_true")
    mcp_commands = parser.add_mutually_exclusive_group()
    mcp_commands.add_argument("--mcp-config", action="store_true")
    mcp_commands.add_argument("--mcp-doctor", action="store_true")
    parser.add_argument("--mcp-port", type=int)
    parser.add_argument("--mcp-output", type=Path)
    for flag in BOOTSTRAP_FLAGS:
        parser.add_argument(flag, action="store_true")
    arguments = parser.parse_args(argv)
    mcp_command = (
        "config" if arguments.mcp_config else "doctor" if arguments.mcp_doctor else None
    )
    if mcp_command is None and (
        arguments.mcp_port is not None or arguments.mcp_output is not None
    ):
        parser.error("--mcp-port and --mcp-output require an MCP command")
    if arguments.mcp_output is not None and not arguments.mcp_config:
        parser.error("--mcp-output can be used only with --mcp-config")
    mcp_port = arguments.mcp_port if arguments.mcp_port is not None else 8000
    if mcp_command is not None and arguments.mcp_port is None:
        try:
            mcp_port = int(os.environ.get("CATLABEL_PORT", "8000"))
        except ValueError:
            parser.error("CATLABEL_PORT must be an integer between 1 and 65535")
    if mcp_command is not None and not 1 <= mcp_port <= 65535:
        parser.error("MCP port must be between 1 and 65535")
    if bool(arguments.artifact) != bool(arguments.sha256):
        parser.error("--artifact and --sha256 must be supplied together")
    if arguments.rollback and arguments.artifact:
        parser.error("Choose either --rollback or --artifact")
    if arguments.update_bundled and (
        arguments.artifact or arguments.rollback or arguments.diagnose
    ):
        parser.error(
            "--update-bundled cannot be combined with artifact, rollback, or diagnosis"
        )
    if arguments.install_ai and arguments.skip_ai:
        parser.error("Choose either --install-ai or --skip-ai")
    if arguments.install_headless and arguments.skip_headless:
        parser.error("Choose either --install-headless or --skip-headless")
    if arguments.install_mcp and arguments.skip_mcp:
        parser.error("Choose either --install-mcp or --skip-mcp")
    if arguments.diagnose and (arguments.artifact or arguments.rollback):
        parser.error("Run diagnosis separately from promotion or rollback")
    if mcp_command is not None:
        bootstrap_options = [
            flag
            for flag in BOOTSTRAP_FLAGS
            if getattr(arguments, flag[2:].replace("-", "_"))
        ]
        if (
            bootstrap_options
            or arguments.artifact
            or arguments.rollback
            or arguments.update_bundled
        ):
            parser.error(
                "MCP commands cannot be combined with bootstrap, artifact, rollback, or update options"
            )
    options = [
        flag
        for flag in BOOTSTRAP_FLAGS
        if getattr(arguments, flag[2:].replace("-", "_"))
    ]
    return arguments, mcp_command, mcp_port, options


def main(argv: Sequence[str] | None = None) -> int:
    arguments, mcp_command, mcp_port, options = _parse_arguments(argv)
    root = (arguments.installation_root or launcher_directory()).resolve()
    setup_options = [
        option for option in options if option not in {"--setup-only", "--diagnose"}
    ]
    try:
        data_directory = _data_directory(root, arguments.data_directory)
        current: InstalledRelease | None = None
        damaged: DamagedReleaseError | None = None
        try:
            current = load_active(root)
        except DamagedReleaseError as error:
            damaged = error

        selected: tuple[Path, str] | None = None
        if arguments.rollback:
            declined = damaged.archive_sha256 if damaged else None
            declined = current.archive_sha256 if current else declined
            current, damaged = rollback(root, data_directory), None
            if declined is not None:
                (root / DECLINED_RELEASE).write_text(declined + "\n", encoding="ascii")
            print(
                f"CatLabel {current.manifest.release_id} is in use again. Your designs were kept."
            )
        elif arguments.artifact:
            selected = (arguments.artifact, arguments.sha256)
        elif mcp_command is None and not arguments.diagnose:
            bundled = _bundled_artifact(root)
            if arguments.update_bundled and bundled is None:
                print("This launcher contains no release.", file=sys.stderr)
                return 1
            if bundled is not None and (
                arguments.update_bundled
                or (current is None and damaged is None)
                # The same files again are always a repair.
                or (damaged is not None and damaged.archive_sha256 == bundled[1])
                or (
                    current is not None
                    and _wants_bundled_release(root, bundled, current)
                )
            ):
                selected = bundled

        if damaged is not None:
            print(damaged, file=sys.stderr)
            if selected is None:
                print(
                    "Start the launcher with --rollback to use the previous release, or "
                    "install this one again with --artifact and its published --sha256.",
                    file=sys.stderr,
                )
                return 1

        if mcp_command is not None:
            target = current.path if current is not None else _source_directory(root)
            if target is None:
                print(
                    "No accepted release or source installation was found. Select an installation before running an MCP command.",
                    file=sys.stderr,
                )
                return 1
            return _run_mcp_command(
                target, data_directory, mcp_command, mcp_port, arguments.mcp_output
            )

        if selected is not None:
            installed = current or damaged
            addons_from = data_directory
            if installed and (installed.path / ".bootstrap-state").is_dir():
                addons_from = installed.path / ".bootstrap-state"
            add_mcp = (
                getattr(sys, "frozen", False)
                and installed is None
                and not arguments.skip_mcp
                and not arguments.skip_headless
                and not arguments.install_mcp
                and not _has_legacy_selection(data_directory)
            )
            try:
                if add_mcp:
                    current = _install_with_default_addon(
                        root, data_directory, selected, setup_options
                    )
                else:
                    current = _install(
                        root, data_directory, selected, setup_options, addons_from
                    )
                print(f"CatLabel {current.manifest.release_id} is installed.")
            except RuntimeBusyError:
                print(
                    "CatLabel is running. Close it, and then start the update again.",
                    file=sys.stderr,
                )
                return 1
            except Exception as error:
                # Nothing was selected, downloaded or restored in its place.
                if current is None:
                    print(f"CatLabel was not installed: {error}", file=sys.stderr)
                    return 1
                print(
                    f"The update failed: {error}\n"
                    f"CatLabel {current.manifest.release_id} is still in use.",
                    file=sys.stderr,
                )
                if arguments.setup_only:
                    return 1
                options = []
        if current is not None:
            target = current.path
        else:
            target = _source_directory(root)
            if target is None and _source_directory(root / "catlabel") is not None:
                target = root / "catlabel"
                print(
                    "Using the existing local installation. Updates require a selected release artifact."
                )
            if target is None:
                print(
                    "No accepted local installation or bundled release was found. Download a release bundle, or supply --artifact and its published --sha256.",
                    file=sys.stderr,
                )
                return 1
        return run_app(target, data_directory, options)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"CatLabel launcher: {error}", file=sys.stderr)
        return 1


def _keep_window_open() -> None:
    """Leave an error on screen if Windows opened this window only for CatLabel."""
    if not getattr(sys, "frozen", False) or platform.system() != "Windows":
        return
    import ctypes

    # The launcher runs as two processes. In a terminal, its shell is a third.
    count = vars(ctypes)["windll"].kernel32.GetConsoleProcessList(
        (ctypes.c_uint * 3)(), 3
    )
    if 0 < count < 3:
        input("Press Enter to close this window.")


if __name__ == "__main__":
    with suppress(KeyboardInterrupt, EOFError):
        status = main()
        if status not in {0, 130}:
            _keep_window_open()
        raise SystemExit(status)

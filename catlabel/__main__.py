import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from . import __version__
from .core.paths import DATA_DIRECTORY
from .core.runtime_lease import RuntimeBusyError, RuntimeLease
from .core.server_security import ServerSecurity


def open_browser_when_ready(
    server,
    port: int,
    *,
    poll_interval: float = 0.1,
    browser_url: str | None = None,
    browser_open=None,
    sleeper=None,
) -> bool:
    """Open CatLabel only after Uvicorn has completed application startup."""
    browser_open = browser_open or webbrowser.open
    sleeper = sleeper or time.sleep

    while not server.started:
        if server.should_exit:
            return False
        sleeper(poll_interval)

    # A new address per version, because a browser may still hold the page that an
    # earlier version served without cache rules.
    browser_open(f"{browser_url or f'http://localhost:{port}'}/?v={__version__}")
    return True


def _port_is_used(settings: ServerSecurity) -> bool:
    host = "127.0.0.1" if settings.host == "0.0.0.0" else settings.host
    try:
        with socket.create_connection((host, settings.port), timeout=1):
            return True
    except OSError:
        return False


def why_not_to_start(settings: ServerSecurity) -> tuple[str, bool] | None:
    """Explain what is in the way, and say whether that is CatLabel itself."""
    port_is_used = _port_is_used(settings)
    try:
        RuntimeLease(DATA_DIRECTORY).acquire().release()
    except RuntimeBusyError:
        if port_is_used:
            return "CatLabel is already running. Opening it in the browser.", True
        return (
            f"Another CatLabel uses the designs in {DATA_DIRECTORY}. Close it, or wait "
            "until its update has finished, and try again.",
            False,
        )
    if port_is_used:
        return (
            f"Another program uses port {settings.port}. Close it, or set CATLABEL_PORT "
            "to another number, such as 8010, and try again.",
            False,
        )
    return None


def main() -> int:
    settings = ServerSecurity.from_environment()
    obstacle = why_not_to_start(settings)
    if obstacle is not None:
        message, is_running = obstacle
        print(message, file=sys.stdout if is_running else sys.stderr)
        if is_running:
            webbrowser.open(settings.browser_url)
        return 0 if is_running else 1

    from .api.main import app

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            timeout_graceful_shutdown=5,
        )
    )

    def stop() -> None:
        server.should_exit = True

    app.state.stop_server = stop
    threading.Thread(
        target=open_browser_when_ready,
        args=(server, settings.port),
        kwargs={"browser_url": settings.browser_url},
        daemon=True,
    ).start()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import http.client
import re
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from . import __version__
from .core.paths import DATA_DIRECTORY
from .core.runtime_lease import RuntimeBusyError, RuntimeLease
from .core.server_security import ServerSecurity


def _address(url: str) -> str:
    """Use a new address per version, because a browser may still hold the page that an
    earlier version served without cache rules."""
    return f"{url}/?v={__version__}"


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

    browser_open(_address(browser_url or f"http://localhost:{port}"))
    return True


def _local_host(settings: ServerSecurity) -> str:
    return "127.0.0.1" if settings.host == "0.0.0.0" else settings.host


def _port_is_used(settings: ServerSecurity) -> bool:
    try:
        with socket.create_connection(
            (_local_host(settings), settings.port), timeout=1
        ):
            return True
    except OSError:
        return False


def _catlabel_answers(settings: ServerSecurity) -> bool:
    """Ask for the sign-in page, which leads to the editor where nobody has to sign in."""
    host = _local_host(settings)
    host = f"[{host}]" if ":" in host else host
    request = urllib.request.Request(
        f"http://{host}:{settings.port}/auth/login", headers={"Host": "localhost"}
    )
    # A proxy for the internet cannot reach this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as answer:
            return re.search(rb"<title>[^<]*CatLabel", answer.read(65_536)) is not None
    except (OSError, http.client.HTTPException):
        return False


def why_not_to_start(settings: ServerSecurity) -> tuple[str, bool] | None:
    """Explain what is in the way, and say whether that is CatLabel itself."""
    port_is_used = _port_is_used(settings)
    try:
        RuntimeLease(DATA_DIRECTORY).acquire().release()
    except RuntimeBusyError:
        if port_is_used and _catlabel_answers(settings):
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
            webbrowser.open(_address(settings.browser_url))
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

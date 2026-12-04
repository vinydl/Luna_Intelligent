import asyncio
import logging
import hashlib
import multiprocessing
import os
import signal
import socket
import tempfile
import time
from pathlib import Path

import uvicorn


logger = logging.getLogger("luna.supervisor")


async def _run_web_server(application, server, restart_event, stop_event) -> None:
    async def drain_and_stop() -> None:
        application.state.shutdown_requested.set()
        # Give open streaming responses time to send their final frames before
        # Uvicorn stops accepting requests and drains connections.
        await asyncio.sleep(0.25)
        server.should_exit = True

    async def request_restart() -> None:
        await drain_and_stop()
        restart_event.set()

    async def watch_supervisor() -> None:
        while not stop_event.is_set():
            await asyncio.sleep(0.25)
        await drain_and_stop()

    application.state.restart_callback = request_restart
    watcher = asyncio.create_task(watch_supervisor(), name="supervisor-stop-watcher")
    try:
        await server.serve()
    finally:
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)


def _serve_web(port: int, restart_event, stop_event) -> None:
    # Keep app construction inside the worker process. Windows spawn workers
    # import this module as __mp_main__, and must not open the app's SQLite stores.
    os.environ["LUNA_SUPERVISED_WORKER"] = "1"
    logging.basicConfig(level=logging.INFO)
    from app.api import create_app

    application = create_app()
    # Live Monitor keeps streaming responses open. Bound graceful shutdown so
    # the in-app restart cannot wait indefinitely for an old SSE connection.
    server = uvicorn.Server(uvicorn.Config(
        application,
        host=os.getenv("LUNA_HOST", "0.0.0.0"),
        port=port,
        # A second worker would duplicate schedulers and broker streams.
        workers=1,
        reload=False,
        timeout_graceful_shutdown=5,
    ))
    asyncio.run(_run_web_server(application, server, restart_event, stop_event))


def _acquire_supervisor_lock(port: int):
    workspace = str(Path(__file__).resolve().parent).casefold()
    lock_key = hashlib.sha256(f"{workspace}:{port}".encode("utf-8")).hexdigest()[:20]
    lock_path = Path(tempfile.gettempdir()) / f"luna-supervisor-{lock_key}.lock"
    lock_file = lock_path.open("a+b")
    lock_file.seek(0, os.SEEK_END)
    if lock_file.tell() == 0:
        lock_file.write(b"\0")
        lock_file.flush()
    lock_file.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        return None
    return lock_file


def _release_supervisor_lock(lock_file) -> None:
    try:
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


def _port_accepting_connections(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def run_supervisor(port: int) -> None:
    lock_file = _acquire_supervisor_lock(port)
    if lock_file is None:
        logger.error("Luna supervisor is already running for this workspace and port; skipping duplicate launch")
        return
    try:
        _run_supervisor(port)
    finally:
        _release_supervisor_lock(lock_file)


def _run_supervisor(port: int) -> None:
    context = multiprocessing.get_context("spawn")
    restart_event = context.Event()
    stop_event = context.Event()
    stop_requested = False

    def handle_stop_signal(_signum, _frame) -> None:
        nonlocal stop_requested
        stop_requested = True
        stop_event.set()

    signal.signal(signal.SIGINT, handle_stop_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_stop_signal)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handle_stop_signal)

    restart_delay = 1.0
    while not stop_requested:
        if _port_accepting_connections(port):
            logger.error("Port %d is already serving; refusing to start a duplicate Luna worker", port)
            return
        restart_event.clear()
        worker = context.Process(target=_serve_web, args=(port, restart_event, stop_event), name="luna-web")
        worker.start()
        logger.info("Luna web worker started on port %d (pid %s)", port, worker.pid)

        restart_requested_at = None
        while worker.is_alive():
            worker.join(timeout=0.25)
            if stop_requested:
                worker.join(timeout=30)
                if worker.is_alive():
                    worker.terminate()
                    worker.join(timeout=5)
                return
            if restart_event.is_set():
                if restart_requested_at is None:
                    restart_requested_at = time.monotonic()
                elif time.monotonic() - restart_requested_at >= 20:
                    logger.error("Luna worker did not finish restart shutdown; terminating pid %s", worker.pid)
                    worker.terminate()
                    worker.join(timeout=5)

        if stop_requested:
            return
        if restart_event.is_set():
            restart_event.clear()
            restart_delay = 1.0
            logger.info("Restarting Luna web worker on port %d", port)
            continue

        if worker.exitcode == 0:
            logger.info("Luna web worker stopped cleanly")
            return

        logger.error(
            "Luna web worker exited with code %s; retrying in %.0f seconds",
            worker.exitcode,
            restart_delay,
        )
        # Ctrl+C must also interrupt the crash-retry backoff promptly.
        stop_event.wait(restart_delay)
        restart_delay = min(restart_delay * 2, 30.0)


if __name__ == "__main__":
    from dotenv import load_dotenv

    multiprocessing.freeze_support()
    # Relative .env and SQLite paths must not depend on the caller's directory.
    os.chdir(Path(__file__).resolve().parent)
    load_dotenv(Path(__file__).resolve().with_name(".env"), override=False)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    port = int(os.getenv("LUNA_PORT", "8000"))
    if not 1 <= port <= 65535:
        raise SystemExit("LUNA_PORT must be between 1 and 65535")
    run_supervisor(port)

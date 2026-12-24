"""Local single-process collector (no Redis/ARQ required).

Run from backend/: `python -m app.worker.local_collector`.
Polls CollectorState for stop requests, reports a clear message when Telegram
is not authorized and shuts down gracefully on SIGINT/SIGTERM or Ctrl+C.
"""

from __future__ import annotations

import asyncio
import signal
import sys
from typing import Any

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import get_session_factory, reset_engine
from app.engines.telegram.collector import Collector
from app.engines.telegram.lock import SessionLockError

logger = get_logger(__name__)


async def run_local_collector(*, idle_seconds: float = 1.0) -> dict[str, Any]:
    """Connect the collector to the configured database and run until stopped."""
    settings = get_settings()
    configure_logging()
    settings.ensure_directories()
    session_factory = get_session_factory()
    collector = await Collector.from_database(
        session_factory, settings=settings, worker_mode="local"
    )
    if collector is None:
        print(
            "Telegram-аккаунт не авторизован. Укажите api_id, api_hash и номер телефона "
            "в разделе «Настройки» веб-интерфейса и подтвердите код.",
            flush=True,
        )
        await reset_engine()
        return {"status": "auth_required"}

    loop = asyncio.get_running_loop()
    stop_requested = False

    def _signal_handler(*_args: Any) -> None:
        nonlocal stop_requested
        stop_requested = True
        collector.request_stop()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                loop.add_signal_handler(sig, _signal_handler)
            except (NotImplementedError, RuntimeError):
                signal.signal(sig, _signal_handler)

    async def _stop_watcher() -> None:
        while not collector._stop_event.is_set():
            await asyncio.sleep(idle_seconds)
            try:
                if await collector._check_stop_requested():
                    collector.request_stop()
                    break
            except Exception:
                pass

    watcher = asyncio.create_task(_stop_watcher())
    try:
        await collector.run(acquire_lock=True)
        return {"status": "stopped", "signal": stop_requested}
    except SessionLockError as exc:
        print(f"Collector не запущен: {exc}", file=sys.stderr, flush=True)
        return {"status": "error", "error": str(exc)}
    except asyncio.CancelledError:
        collector.request_stop()
        await collector.stop()
        return {"status": "stopped"}
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
        await reset_engine()


def main() -> None:
    result = asyncio.run(run_local_collector())
    if result.get("status") == "error":
        sys.exit(1)


if __name__ == "__main__":
    main()


__all__ = ["main", "run_local_collector"]


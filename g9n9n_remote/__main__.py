"""CLI entrypoint for the G9N9N Key Mapper Daemon."""

import logging
import signal

from g9n9n_remote.daemon import run_daemon
from g9n9n_remote.evdev_adapter import (
    EvdevInputSource,
    EvdevUInputSink,
    list_evdev_devices,
)


def main() -> int:
    """Run the G9N9N key-mapping daemon with automatic reconnect."""
    def _handle_sigterm(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    sink = EvdevUInputSink()
    try:
        run_daemon(
            list_devices=list_evdev_devices,
            open_source=EvdevInputSource,
            sink=sink,
        )
    except KeyboardInterrupt:
        return 0
    finally:
        sink.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

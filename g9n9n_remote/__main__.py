"""CLI entrypoint for the G9N9N Key Mapper Daemon."""

import signal
import sys

from g9n9n_remote.daemon import run_session
from g9n9n_remote.discovery import find_g9n9n_device
from g9n9n_remote.evdev_adapter import (
    EvdevInputSource,
    EvdevUInputSink,
    list_evdev_devices,
)


def main() -> int:
    """Discover G9N9N remote and run a key-mapping session."""
    def _handle_sigterm(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)

    target = find_g9n9n_device(list_evdev_devices())
    if target is None:
        print("G9N9N remote not found.", file=sys.stderr)
        return 1

    source = EvdevInputSource(target.path)
    sink = EvdevUInputSink()
    try:
        run_session(source, sink)
    except KeyboardInterrupt:
        return 0
    finally:
        source.close()
        sink.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

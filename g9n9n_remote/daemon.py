"""Session runner and reconnect loop for the G9N9N Key Mapper Daemon."""

from collections.abc import Callable, Iterable
import logging
import threading
import time

from g9n9n_remote.discovery import InputDeviceInfo, find_g9n9n_device
from g9n9n_remote.events import InputDeviceSource, VirtualKeyboardSink
from g9n9n_remote.mapper import KeyMapper

_LOGGER = logging.getLogger(__name__)


def run_session(
    source: InputDeviceSource,
    sink: VirtualKeyboardSink,
    mapper: KeyMapper | None = None,
    *,
    clock: Callable[[], float] = time.time,
) -> None:
    """Grab source, map incoming events to sink, and guarantee cleanup on exit."""
    active_mapper = KeyMapper(sink) if mapper is None else mapper
    grabbed = False
    try:
        source.grab()
        grabbed = True
        for event in source.read_events():
            if event is None:
                active_mapper.tick(clock())
            else:
                active_mapper.handle_event(event)
    finally:
        active_mapper.release_all()
        if grabbed:
            try:
                source.ungrab()
            except OSError:
                pass


def _should_stop(
    stop_event: threading.Event | None,
    cycles: int,
    max_cycles: int | None,
) -> bool:
    if stop_event is not None and stop_event.is_set():
        return True
    return max_cycles is not None and cycles >= max_cycles


def run_daemon(
    list_devices: Callable[[], Iterable[InputDeviceInfo]],
    open_source: Callable[[str], InputDeviceSource],
    sink: VirtualKeyboardSink,
    *,
    poll_interval: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    stop_event: threading.Event | None = None,
    max_cycles: int | None = None,
    log: logging.Logger | None = None,
    mapper_factory: Callable[[], KeyMapper] | None = None,
    on_reconnect: Callable[[], None] | None = None,
    on_connect: Callable[[str, bool], None] | None = None,
    on_disconnect: Callable[[str, OSError], None] | None = None,
) -> None:
    """Continuously discover G9N9N and run mapping sessions with reconnect recovery."""
    active_logger = _LOGGER if log is None else log
    cycles = 0
    has_connected = False

    try:
        while not _should_stop(stop_event, cycles, max_cycles):
            cycles += 1
            try:
                target = find_g9n9n_device(list_devices())
            except OSError as exc:
                active_logger.warning("Failed to list input devices: %s", exc)
                target = None

            if target is None:
                if _should_stop(stop_event, cycles, max_cycles):
                    break
                sleep_fn(poll_interval)
                continue

            source: InputDeviceSource | None = None
            try:
                source = open_source(target.path)
                active_logger.info("Connected to G9N9N remote at %s", target.path)
                reconnected = has_connected
                if on_connect is not None:
                    try:
                        on_connect(target.path, reconnected)
                    except Exception as exc:
                        active_logger.warning("Connect callback failed: %s", exc)
                if has_connected and on_reconnect is not None:
                    try:
                        on_reconnect()
                    except Exception as exc:
                        active_logger.warning("Reconnect callback failed: %s", exc)
                has_connected = True
                session_mapper = None if mapper_factory is None else mapper_factory()
                run_session(source, sink, mapper=session_mapper)
            except OSError as exc:
                active_logger.warning(
                    "G9N9N device disconnected (%s): %s; waiting to reconnect.",
                    target.path,
                    exc,
                )
                if on_disconnect is not None:
                    try:
                        on_disconnect(target.path, exc)
                    except Exception as cb_exc:
                        active_logger.warning("Disconnect callback failed: %s", cb_exc)
            finally:
                if source is not None:
                    try:
                        source.close()
                    except OSError:
                        pass

            if _should_stop(stop_event, cycles, max_cycles):
                break
            sleep_fn(poll_interval)
    except KeyboardInterrupt:
        active_logger.info("Stopping G9N9N daemon on interrupt.")

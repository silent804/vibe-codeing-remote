"""Session runner coordinating grab, event mapping, key release, and ungrab."""

from g9n9n_remote.events import InputDeviceSource, VirtualKeyboardSink
from g9n9n_remote.mapper import KeyMapper


def run_session(
    source: InputDeviceSource,
    sink: VirtualKeyboardSink,
    mapper: KeyMapper | None = None,
) -> None:
    """Grab source, map incoming events to sink, and guarantee cleanup on exit."""
    active_mapper = KeyMapper(sink) if mapper is None else mapper
    grabbed = False
    try:
        source.grab()
        grabbed = True
        for event in source.read_events():
            active_mapper.handle_event(event)
    finally:
        active_mapper.release_all()
        if grabbed:
            try:
                source.ungrab()
            except OSError:
                pass

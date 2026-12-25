"""GNOME system tray launcher and Control Center Web UI entrypoint."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
import logging
from pathlib import Path
import signal
import threading
from typing import Any
import webbrowser

_LOGGER = logging.getLogger(__name__)

from g9n9n_remote.control_backend import ControlBackend
from g9n9n_remote.palette_osd import attach_palette_osd, load_gtk_osd_toolkit
from g9n9n_remote.system import SubprocessCommandRunner
from g9n9n_remote.web_ui import DEFAULT_HOST, DEFAULT_PORT, ControlCenterServer

APP_ID = "g9n9n-remote-ui"
ICON_NAME = "audio-input-microphone"
REFRESH_INTERVAL_SECONDS = 5


def resolve_tray_icon() -> str:
    """Return path to bundled remote SVG tray icon, or fallback theme icon name."""
    bundled = Path(__file__).resolve().with_name("assets") / "g9n9n-remote-tray.svg"
    if bundled.is_file():
        return str(bundled)
    return ICON_NAME


def build_tray_summary(status: dict[str, Any]) -> str:
    """Build a concise human-readable status summary for the tray menu."""
    sources = status.get("sources") or []
    active_mic = "None"
    for source in sources:
        if isinstance(source, dict) and source.get("is_default"):
            active_mic = str(source.get("description") or source.get("name") or "Unknown")
            break

    remote_state = "Connected" if status.get("g9n9n_connected") else "Disconnected"
    services = status.get("services") or {}
    atv_state = str(services.get("atvvoice.service", "unknown"))
    mapper_state = str(services.get("g9n9n-remote.service", "unknown"))
    return (
        f"Mic: {active_mic} | Remote: {remote_state} | "
        f"ATVVoice: {atv_state} | Mapper: {mapper_state}"
    )


def _load_tray_toolkit() -> tuple[Any, Any, Any] | None:
    """Import Gtk, GLib, and AyatanaAppIndicator3 (or AppIndicator3 fallback)."""
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk

        try:
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as AppIndicator3
        except (ValueError, ImportError):
            gi.require_version("AppIndicator3", "0.1")
            from gi.repository import AppIndicator3

        return Gtk, GLib, AppIndicator3
    except (ImportError, ValueError, AttributeError):
        return None


def _default_server_factory(host: str, port: int) -> ControlCenterServer:
    backend = ControlBackend(runner=SubprocessCommandRunner())
    return ControlCenterServer(backend=backend, host=host, port=port)


def _safe_summary(backend: Any) -> str:
    try:
        return build_tray_summary(backend.get_status())
    except Exception:
        return "Status unavailable"


def _build_tray_menu(
    gtk_mod: Any,
    glib_mod: Any,
    indicator: Any,
    backend: Any,
    url: str,
    browser_opener: Callable[[str], Any],
    on_quit: Callable[[], None],
) -> None:
    menu = gtk_mod.Menu()

    status_item = gtk_mod.MenuItem(label=_safe_summary(backend))
    status_item.set_sensitive(False)
    status_item.show()
    menu.append(status_item)

    def _apply_summary(summary: str) -> bool:
        status_item.set_label(summary)
        return False

    def _run_refresh_async() -> None:
        def _worker() -> None:
            summary = _safe_summary(backend)
            glib_mod.idle_add(_apply_summary, summary)

        threading.Thread(target=_worker, daemon=True).start()

    def refresh_status() -> bool:
        _run_refresh_async()
        return True

    def on_switch_mic(_widget: Any) -> None:
        def _worker() -> None:
            try:
                backend.switch_mic()
            finally:
                summary = _safe_summary(backend)
                glib_mod.idle_add(_apply_summary, summary)

        threading.Thread(target=_worker, daemon=True).start()

    switch_item = gtk_mod.MenuItem(label="Switch Microphone")
    switch_item.connect("activate", on_switch_mic)
    switch_item.show()
    menu.append(switch_item)

    def on_restart_atvvoice(_widget: Any) -> None:
        def _worker() -> None:
            try:
                backend.restart_service("atvvoice.service")
            except Exception as exc:
                _LOGGER.warning("Failed to restart atvvoice.service from tray: %s", exc)
            finally:
                summary = _safe_summary(backend)
                glib_mod.idle_add(_apply_summary, summary)

        threading.Thread(target=_worker, daemon=True).start()

    restart_item = gtk_mod.MenuItem(label="Restart ATVVoice")
    restart_item.connect("activate", on_restart_atvvoice)
    restart_item.show()
    menu.append(restart_item)

    open_item = gtk_mod.MenuItem(label="Open Control Center")
    open_item.connect("activate", lambda _widget: browser_opener(url))
    open_item.show()
    menu.append(open_item)

    quit_item = gtk_mod.MenuItem(label="Quit")
    quit_item.connect("activate", lambda _widget: on_quit())
    quit_item.show()
    menu.append(quit_item)

    indicator.set_menu(menu)
    glib_mod.timeout_add_seconds(REFRESH_INTERVAL_SECONDS, refresh_status)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the Control Center tray launcher."""
    parser = argparse.ArgumentParser(
        prog=APP_ID,
        description="G9N9N Control Center GNOME Tray and local Web UI",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Local HTTP port for the Web UI (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Run without the GNOME system tray icon (Web UI fallback mode)",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Open the Control Center Web UI in the default browser on startup",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser in fallback mode",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def _install_sigterm_handler(callback: Callable[[], None]) -> Any:
    if threading.current_thread() is not threading.main_thread():
        return None
    previous = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, lambda _signum, _frame: callback())
    return previous


def main(
    argv: Sequence[str] | None = None,
    *,
    server_factory: Callable[[str, int], Any] | None = None,
    browser_opener: Callable[[str], Any] | None = None,
    stop_event: threading.Event | None = None,
) -> int:
    """Start the Control Center Web UI server and GNOME tray (with headless fallback)."""
    args = parse_args(argv)
    make_server = server_factory or _default_server_factory
    open_browser = browser_opener or webbrowser.open
    shutdown_event = stop_event or threading.Event()

    server = make_server(DEFAULT_HOST, args.port)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    toolkit = None if args.no_tray else _load_tray_toolkit()
    previous_sigterm = None

    try:
        if toolkit is not None:
            gtk_mod, glib_mod, indicator_mod = toolkit
            if args.open_browser and not args.no_browser:
                open_browser(server.url)

            indicator = indicator_mod.Indicator.new(
                APP_ID,
                resolve_tray_icon(),
                indicator_mod.IndicatorCategory.APPLICATION_STATUS,
            )
            indicator.set_status(indicator_mod.IndicatorStatus.ACTIVE)

            def quit_tray() -> bool:
                shutdown_event.set()
                gtk_mod.main_quit()
                return False

            previous_sigterm = _install_sigterm_handler(
                lambda: glib_mod.idle_add(quit_tray)
            )
            _build_tray_menu(
                gtk_mod=gtk_mod,
                glib_mod=glib_mod,
                indicator=indicator,
                backend=server.backend,
                url=server.url,
                browser_opener=open_browser,
                on_quit=quit_tray,
            )
            osd_toolkit = load_gtk_osd_toolkit()
            if osd_toolkit is not None:
                osd_gtk, osd_gdk, osd_glib = osd_toolkit
                attach_palette_osd(osd_gtk, osd_gdk, osd_glib, server.backend)
            try:
                gtk_mod.main()
            except KeyboardInterrupt:
                pass
        else:
            osd_toolkit = None if args.no_tray else load_gtk_osd_toolkit()
            if osd_toolkit is not None:
                osd_gtk, osd_gdk, osd_glib = osd_toolkit
                if args.open_browser and not args.no_browser:
                    open_browser(server.url)

                def quit_osd() -> bool:
                    shutdown_event.set()
                    osd_gtk.main_quit()
                    return False

                previous_sigterm = _install_sigterm_handler(
                    lambda: osd_glib.idle_add(quit_osd)
                )
                attach_palette_osd(osd_gtk, osd_gdk, osd_glib, server.backend)
                try:
                    osd_gtk.main()
                except KeyboardInterrupt:
                    pass
            else:
                previous_sigterm = _install_sigterm_handler(shutdown_event.set)
                if not args.no_browser:
                    open_browser(server.url)
                try:
                    shutdown_event.wait()
                except KeyboardInterrupt:
                    pass
    finally:
        if previous_sigterm is not None and threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, previous_sigterm)
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

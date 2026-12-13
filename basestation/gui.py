# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : gui.py
# purpose       : tkinter status display for the basestation, with a
#                 headless fallback for services and tests
# created on    : 7/12/2026 - Ryan
# last modified : 11/9/2026 - Zach
# ------------------------------------------------------------------
"""Basestation display.

The control loop hands the display one snapshot dict per cycle via
update(); the GUI redraws from the latest snapshot on a 100 ms timer on
the tkinter main thread. Use create_display() to get the GUI, or the
headless fallback when XBEE_NO_GUI is set or tkinter is unavailable.
"""

import logging
import threading
import time

from basestation.panels.status import RED, STATUS_NOT_CONNECTED, YELLOW
from basestation.pages.basestation_page import MODULE_LABELS, BasestationPage
from basestation.pages.life_page import (
    LIFE_PANEL_CLASSES, LifeDetectionPage)
from basestation.pages.sim_inputs_page import SimInputsPage
from basestation.protocol import env_flag

log = logging.getLogger(__name__)

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None

WINDOW_SIZE = "800x640"
REFRESH_PERIOD_MS = 50
LIFE_PANEL_KEYS = tuple(panel.key for panel in LIFE_PANEL_CLASSES)
TELEMETRY_TIMEOUT = 2.5 # should never be less than 1.5
PAGE_STATUS_WIDTH = 118
PAGE_STATUS_HEIGHT = 20
PAGE_STATUS_RADIUS = 9

def telemetry_stale(telemetry: dict, now: float) -> bool:
    """True only after rover telemetry has arrived and then gone quiet.

    No telemetry yet is not stale: the Basestation tab must keep showing the
    local inputs and link status while waiting for the rover's first packet.
    """
    received_at = telemetry.get("_received_at")
    if not isinstance(received_at, (int, float)):
        return False
    return now - received_at >= TELEMETRY_TIMEOUT


def create_display(simulation: bool = False, with_sim_inputs: bool = False):
    """The tkinter display, or the headless one when GUI is unavailable."""
    if env_flag("XBEE_NO_GUI") or tk is None:
        log.info("Using headless display")
        return HeadlessDisplay()
    try:
        return Display(simulation, with_sim_inputs=with_sim_inputs)
    except Exception as exc:
        log.warning("GUI unavailable (%s) - using headless display", exc)
        return HeadlessDisplay()


class HeadlessDisplay:
    """No-op display for systemd services and tests."""

    root = None

    def update(self, snapshot: dict):
        pass

    def run(self, should_quit):
        while not should_quit():
            time.sleep(0.1)

    def quit(self):
        pass


class Display:
    """Tkinter GUI: mode/status sidebar, input devices, module telemetry."""

    def __init__(self, simulation: bool, with_sim_inputs: bool = False):
        self.simulation = simulation
        self.with_sim_inputs = with_sim_inputs
        self._lock = threading.Lock()
        self._snapshot = {}
        self._started_at = time.time()
        self._module_view = "nothing"
        self._view_override = None  # dropdown selection in simulation mode
        self._view_dropdown = None
        self._mode_listeners = []
        self.sim_inputs_page = None

        self.root = tk.Tk()
        self.root.title("SPEX Rover Basestation Control")
        self.root.geometry(WINDOW_SIZE)
        self._build_ui()

    # ------------------------------------------------------------------
    # Display API (called from the control thread)
    # ------------------------------------------------------------------

    def update(self, snapshot: dict):
        with self._lock:
            self._snapshot = snapshot

    def run(self, should_quit):
        def _check_quit():
            if should_quit():
                self.root.quit()
            else:
                self.root.after(REFRESH_PERIOD_MS, _check_quit)

        self.root.after(REFRESH_PERIOD_MS, _check_quit)
        self.root.after(REFRESH_PERIOD_MS, self._refresh)
        self.root.mainloop()

    def quit(self):
        try:
            self.root.after_idle(self.root.quit)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # Imported here so the headless display never needs tkinter.
        from basestation.pages.arm_page import ArmPage
        from basestation.pages.spectrometer_page import SpectrometerPage
        from basestation.pages.telemetry_page import TelemetryPage

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(self.root)
        notebook.grid(row=0, column=0, sticky="nsew")
        self.notebook = notebook
        self._build_page_status_pill()

        self.basestation_page = BasestationPage(notebook, self)
        notebook.add(self.basestation_page.frame, text="Basestation")
        self.arm_page = ArmPage(notebook)
        notebook.add(self.arm_page.frame, text="Arm")
        self.life_page = LifeDetectionPage(notebook)
        notebook.add(self.life_page.frame, text="Life Detection")
        self._life_tab = str(self.life_page.frame)
        self.spectrometer = SpectrometerPage(notebook)
        notebook.add(self.spectrometer.frame, text="Spectrometer")
        self._spectrometer_tab = str(self.spectrometer.frame)
        self.telemetry_page = TelemetryPage(notebook)
        notebook.add(self.telemetry_page.frame, text="Telemetry")
        if self.with_sim_inputs:
            self.sim_inputs_page = SimInputsPage(notebook)
            notebook.add(self.sim_inputs_page.frame, text="Sim Inputs")

        # PageUp/PageDown are global: they cycle every basestation page,
        # including from inside the input panels.  In Arm mode they no
        # longer jog the elbow; the SpaceMouse and Left/Right still do.
        self.root.bind_all(
            "<Prior>", lambda event: self._on_page_key(event, -1))
        self.root.bind_all(
            "<Next>", lambda event: self._on_page_key(event, 1))
        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _build_page_status_pill(self):
        """Rover-status pill at the right edge of the tab strip."""
        background = ttk.Style(self.root).lookup(
            "TNotebook", "background") or self.root.cget("background")
        self.page_status = tk.Canvas(
            self.notebook, width=PAGE_STATUS_WIDTH,
            height=PAGE_STATUS_HEIGHT, background=background,
            highlightthickness=0, borderwidth=0)
        self.page_status.place(relx=1.0, x=-10, y=3, anchor="ne")
        self._page_status_shape = self._rounded_rect(
            self.page_status, 1, 1, PAGE_STATUS_WIDTH - 1,
            PAGE_STATUS_HEIGHT - 1, PAGE_STATUS_RADIUS, fill=RED)
        self._page_status_text = self.page_status.create_text(
            PAGE_STATUS_WIDTH / 2, PAGE_STATUS_HEIGHT / 2,
            text=STATUS_NOT_CONNECTED, fill="#ffffff",
            font=("Arial", 8, "bold"))

    @staticmethod
    def _rounded_rect(canvas, x0, y0, x1, y1, radius, **kwargs):
        """Draw a rounded rectangle as a smoothed polygon."""
        r = radius
        return canvas.create_polygon(
            x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
            x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
            x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
            smooth=True, splinesteps=12, **kwargs)

    def _set_page_status(self, text, color):
        """Update the tab-strip pill text and color."""
        if getattr(self, "page_status", None) is None:
            return
        foreground = "#000000" if color == YELLOW else "#ffffff"
        self.page_status.itemconfig(self._page_status_shape, fill=color)
        self.page_status.itemconfig(
            self._page_status_text, text=text, fill=foreground)

    def _switch_page(self, delta):
        """Cycle notebook pages with PageUp (-1) / PageDown (+1)."""
        tabs = self.notebook.tabs()
        if not tabs:
            return "break"
        current = self.notebook.index(self.notebook.select())
        self.notebook.select(tabs[(current + delta) % len(tabs)])
        return "break"

    def _on_page_key(self, event, delta):
        """PageUp/PageDown cycle pages; Shift+them cycles Life panels."""
        if event.state & 0x0001 and self._module_view == "life":
            self._cycle_life_panel(delta)
            return "break"
        return self._switch_page(delta)

    def _cycle_life_panel(self, delta):
        index = LIFE_PANEL_KEYS.index(self._life_panel_key)
        self._life_panel_key = LIFE_PANEL_KEYS[
            (index + delta) % len(LIFE_PANEL_KEYS)]
        self._show_main_module_panel()

    def _on_tab_changed(self, _event):
        selected = self.notebook.select()
        if selected == self._life_tab:
            self.life_page.refresh()
        elif selected == self._spectrometer_tab:
            # The canvas has its real size only after the tab is mapped.
            self.spectrometer.frame.after_idle(self.spectrometer.refresh)

    def _main_module_panel_key(self):
        if self._module_view == "life":
            return self._life_panel_key
        if self._module_view in ("arm", "auto"):
            return self._module_view
        return None

    def _show_main_module_panel(self):
        """Show the current module panel, or the waiting placeholder."""
        key = self._main_module_panel_key()
        if key == self._visible_module_panel:
            if key is None:
                self._set_placeholder_text()
            return
        self._visible_module_panel = key
        for name, panel in self._module_panels.items():
            if name == key:
                panel.frame.grid()
            else:
                panel.frame.grid_remove()
        if key is None:
            self._set_placeholder_text()
            self._module_placeholder.grid()
        else:
            self._module_placeholder.grid_remove()

    def _set_placeholder_text(self):
        self._module_placeholder.config(
            text="Waiting for rover telemetry...")

    # ------------------------------------------------------------------
    # Redraw (tkinter main thread)
    # ------------------------------------------------------------------

    def _refresh(self):
        with self._lock:
            snap = self._snapshot
        try:
            now = time.time()
            telemetry = snap.get("telemetry", {})
            if telemetry_stale(telemetry, now):
                self._reset_display()
            elif snap:
                self._draw_status(snap)
                self._pick_module_view(telemetry)
                self._draw_panels(telemetry, snap)
                self._show_main_module_panel()
                self.arm_page.update(telemetry, snap)
                self.life_page.update(snap)
                self.spectrometer.update(telemetry)
                self.telemetry_page.update(telemetry)
        except Exception:
            log.exception("GUI refresh error")
        self.root.after(REFRESH_PERIOD_MS, self._refresh)

    def _reset_display(self):
        """Clear the rover-derived status and module panels on stale data.

        The input-device text box keeps its last content because it
        describes local basestation state and is still useful when the
        rover has gone quiet.
        """
        text, color = self.status_panel.reset()
        self._set_page_status(text, color)
        for panel in getattr(self, "_module_panels", {}).values():
            panel.reset()
        page = getattr(self, "arm_page", None)
        if page is not None:
            page.clear()
        page = getattr(self, "life_page", None)
        if page is not None:
            page.clear()
        page = getattr(self, "spectrometer", None)
        if page is not None:
            page.clear()
        page = getattr(self, "telemetry_page", None)
        if page is not None:
            page.clear()
        self._module_view = "nothing"
        self._show_main_module_panel()
        if not self.simulation:
            self._view_override = None
        if self.simulation and getattr(self, "_view_dropdown", None) is not None:
            # Keep the operator's simulation selection across a telemetry
            # gap or a Gazebo restart instead of snapping back to None.
            self._view_var.set(
                MODULE_LABELS[self._view_override or "nothing"])

    def _draw_status(self, snap):
        """Refresh the sidebar and mirror its status on the tab pill."""
        telemetry = snap.get("telemetry", {})
        text, color = self.status_panel.update(telemetry, snap)
        self._set_page_status(text, color)

    def _draw_panels(self, telemetry, snap):
        """Refresh the Inputs panel and every selectable module panel."""
        try:
            self.inputs_panel.update(
                telemetry, snap, module_view=self._module_view)
        except Exception:
            log.exception("Inputs panel refresh error")
        for key, panel in self._module_panels.items():
            try:
                panel.update(telemetry, snap, module_view=self._module_view)
            except Exception:
                log.exception("%s panel refresh error", key)

    def _pick_module_view(self, telemetry):
        if self.simulation and self._view_override:
            self._set_module_view(self._view_override)
            return self._module_view
        # Follow whichever subsystem the rover reports as enabled.
        for view, key in (("arm", "arm_enabled"), ("auto", "auto_enabled"),
                          ("life", "life_enabled")):
            if telemetry.get(key):
                self._set_module_view(view)
                return self._module_view
        # An E-STOP clears the live enable levels while the module's own
        # telemetry keeps streaming.  Keep the last module on screen so its
        # data stays visible; the sidebar already shows the stopped state.
        if telemetry.get("rover_estop") and self._module_view != "nothing":
            return self._module_view
        self._set_module_view("nothing")
        return self._module_view

    def _set_module_view(self, view):
        if self._module_view == view:
            return
        if view != "arm":
            # Drop the arm panel's local toggle latches so returning to Arm
            # resynchronizes from live telemetry instead of stale edges.
            panel = getattr(self, "arm_panel", None)
            if panel is not None:
                panel.reset()
        self._module_view = view
        self._show_main_module_panel()
        if self.simulation and self._view_dropdown is not None:
            self._view_var.set(MODULE_LABELS[view])
        for listener in tuple(self._mode_listeners):
            try:
                listener(view)
            except Exception:
                log.exception("Mode listener failed")

    def set_mode_from_control(self, mode):
        """Follow a mode change made outside this display (Gazebo/sim)."""
        self._set_module_view(mode)

    def add_mode_listener(self, listener):
        if listener not in self._mode_listeners:
            self._mode_listeners.append(listener)
            listener(self._module_view)

    def _on_view_selected(self, _event):
        selected = self._view_var.get()
        self._view_override = next(
            (key for key, label in MODULE_LABELS.items() if label == selected),
            None)
        if self._view_override:
            self._set_module_view(self._view_override)

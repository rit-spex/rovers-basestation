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

from basestation.gui_arm_elements import (ARM_ANGLE_KEYS, ArmPanel,
                                          arm_keyboard_lines,
                                          keyboard_key_lines, text_table)
from basestation.keyboard import HELD, JUST_PRESSED, Keyboard
from basestation.protocol import CONSTANTS, MessageEncoder, env_flag

log = logging.getLogger(__name__)

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk
except ImportError:
    tk = None
    tkfont = None

WINDOW_SIZE = "800x640"
REFRESH_PERIOD_MS = 50
SIDEBAR_WIDTH = 200
INDICATOR_SIZE = 25
# Status indicators are nudged left of the sidebar edge.
STATUS_INDICATOR_RIGHT_PAD = 10
RED, GREEN, BLUE, GRAY = "#a51d2d", "#26a269", "#1c71d8", "#333"
YELLOW = "#e5a50a"
TELEMETRY_TIMEOUT = 2.5 # should never be less than 1.5

# Rover Status row text.  The indicator colour is derived with the same
# values so the label and box can never disagree.
STATUS_NOT_CONNECTED = "Not Connected"
STATUS_ESTOPPED = "E-Stopped"
STATUS_READY = "Ready"

# Which telemetry signals each module view shows, from the protocol itself
_MESSAGES = MessageEncoder().get_messages().values()
_SIGNALS = {m["name"]: set(m["values"]) for m in _MESSAGES}
MODULE_SIGNALS = {
    "life": _SIGNALS["life_detection"],
    "arm": _SIGNALS["arm_encoders"],
    "auto": _SIGNALS["drive_imu"],
}
MODULE_LABELS = {"nothing": "None", "arm": "Arm",
                 "life": "Life Detection", "auto": "Autonomous"}

# Xbox button pairs shown as Left/Right columns in the devices panel.
XBOX_TABLE_ROWS = (
    ("A/B", CONSTANTS.XBOX.BUTTON.A_STR, CONSTANTS.XBOX.BUTTON.B_STR),
    ("X/Y", CONSTANTS.XBOX.BUTTON.X_STR, CONSTANTS.XBOX.BUTTON.Y_STR),
    ("Bumpers", CONSTANTS.XBOX.BUTTON.LEFT_BUMPER_STR,
     CONSTANTS.XBOX.BUTTON.RIGHT_BUMPER_STR),
    ("Triggers", CONSTANTS.XBOX.TRIGGER.AXIS_LT_STR,
     CONSTANTS.XBOX.TRIGGER.AXIS_RT_STR),
)
XBOX_STICK_SIGNALS = (CONSTANTS.XBOX.JOYSTICK.AXIS_LY_STR,
                      CONSTANTS.XBOX.JOYSTICK.AXIS_RY_STR)


def telemetry_stale(telemetry: dict, now: float) -> bool:
    """True only after rover telemetry has arrived and then gone quiet.

    No telemetry yet is not stale: the Basestation tab must keep showing the
    local inputs and link status while waiting for the rover's first packet.
    """
    received_at = telemetry.get("_received_at")
    if not isinstance(received_at, (int, float)):
        return False
    return now - received_at >= TELEMETRY_TIMEOUT


def rover_status_style(telemetry: dict) -> tuple[str, str]:
    """Return the Rover Status label and indicator colour.

    Not Connected (red) covers both "no packet yet" and stale telemetry.
    E-Stopped (yellow) is a live rover reporting its E-STOP latch.  Ready
    (green) is a live rover with the E-STOP clear.
    """
    if "rover_estop" not in telemetry:
        return STATUS_NOT_CONNECTED, RED
    if telemetry["rover_estop"]:
        return STATUS_ESTOPPED, YELLOW
    return STATUS_READY, GREEN


def _auto_mode_labels():
    """Auto-state value -> sidebar label.

    Newer protocol revisions drop the mode names, so fall back to the
    numeric range when the protocol only publishes min/max.
    """
    states = CONSTANTS.AUTO_STATE
    names = getattr(states, "NAME_BY_VALUE", None)
    if names:
        return {value: name.removeprefix("auto_").capitalize()
                for value, name in names.items()}
    return {value: str(value) for value in range(states.MIN, states.MAX + 1)}


def _font_one_point_smaller(widget):
    """Return the widget's font descriptor, one point smaller."""
    font = tkfont.Font(root=widget, font=widget.cget("font"))
    return (font.actual("family"), font.actual("size") - 1,
            font.actual("weight"))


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
        self._drive_speeds = range(CONSTANTS.DRIVE_SPEED.MIN,
                                   CONSTANTS.DRIVE_SPEED.MAX + 1,
                                   CONSTANTS.DRIVE_SPEED.INCREMENT)
        self._auto_modes = _auto_mode_labels()
        self._lock = threading.Lock()
        self._snapshot = {}
        self._started_at = time.time()
        self._module_view = "nothing"
        self._view_override = None  # dropdown selection in simulation mode
        self._view_dropdown = None
        self._mode_listeners = []
        self.sim_inputs_frame = None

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
        from basestation.gui_life_elements import LifePage
        from basestation.gui_spectrometer import SpectrometerPage

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(self.root)
        notebook.grid(row=0, column=0, sticky="nsew")
        self.notebook = notebook

        main_tab = ttk.Frame(notebook)
        notebook.add(main_tab, text="Basestation")
        self.life_page = LifePage(notebook)
        notebook.add(self.life_page.frame, text="Life Detection")
        self._life_tab = str(self.life_page.frame)
        self.spectrometer = SpectrometerPage(notebook)
        notebook.add(self.spectrometer.frame, text="Spectrometer")
        self._spectrometer_tab = str(self.spectrometer.frame)
        if self.with_sim_inputs:
            self.sim_inputs_frame = ttk.Frame(notebook)
            notebook.add(self.sim_inputs_frame, text="Sim Inputs")

        # PageUp/PageDown are global: they cycle every basestation page,
        # including from inside the input panels.  In Arm mode they no
        # longer jog the elbow; the SpaceMouse and Left/Right still do.
        self.root.bind_all("<Prior>", lambda _event: self._switch_page(-1))
        self.root.bind_all("<Next>", lambda _event: self._switch_page(1))
        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        main = ttk.Frame(main_tab, padding=8)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        if self.simulation:
            self._build_sim_banner(main)

        content = ttk.Frame(main)
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)
        self._build_sidebar(content)
        self._build_panels(content)

    def _switch_page(self, delta):
        """Cycle notebook pages with PageUp (-1) / PageDown (+1)."""
        tabs = self.notebook.tabs()
        if not tabs:
            return "break"
        current = self.notebook.index(self.notebook.select())
        self.notebook.select(tabs[(current + delta) % len(tabs)])
        return "break"

    def _on_tab_changed(self, _event):
        selected = self.notebook.select()
        if selected == self._life_tab:
            self.life_page.refresh()
        elif selected == self._spectrometer_tab:
            # The canvas has its real size only after the tab is mapped.
            self.spectrometer.frame.after_idle(self.spectrometer.refresh)

    def _build_sim_banner(self, parent):
        banner = tk.Frame(parent, background="#d22")
        banner.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        banner.columnconfigure(0, weight=1)
        tk.Label(banner, text="SIMULATION MODE", background="#d22",
                 foreground="white", font=("Arial", 16, "bold"), pady=12,
                 ).grid(row=0, column=0, sticky="w", padx=16)
        self._view_var = tk.StringVar(value=MODULE_LABELS["nothing"])
        self._view_dropdown = ttk.Combobox(
            banner, textvariable=self._view_var,
            values=list(MODULE_LABELS.values()),
            state="readonly", width=18)
        self._view_dropdown.grid(row=0, column=1, padx=12)
        self._view_dropdown.bind("<<ComboboxSelected>>", self._on_view_selected)

    def _build_sidebar(self, parent):
        sidebar = ttk.Frame(parent, padding=4, width=SIDEBAR_WIDTH)
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.grid_propagate(False)

        self._indicators = {}
        self._indicator_labels = {}
        row = 0
        for name, with_label in (("Rover Status", True),
                                 ("Arm Toggle", False),
                                 ("Life Toggle", False), ("Reverse", False)):
            row = self._add_indicator(sidebar, row, name, with_label)
        # Before the first telemetry packet there is no rover connection to
        # report; show that explicitly instead of a bare red box.
        self._indicator_labels["Rover Status"].config(
            text=STATUS_NOT_CONNECTED)

        speeds = [(percent, f"{percent}%") for percent in self._drive_speeds]
        row, self.speed_boxes = self._add_bar(
            sidebar, row, "Drive Speed", speeds, INDICATOR_SIZE // 2)
        modes = list(self._auto_modes.items())
        row, self.mode_boxes = self._add_bar(
            sidebar, row, "Control Mode", modes, INDICATOR_SIZE)

        self.comm_label = ttk.Label(sidebar, text="-", justify="left")
        self.comm_label.grid(row=row, column=0, sticky="w")
        self.updates_label = ttk.Label(sidebar, text="Updates: 0")
        self.updates_label.grid(row=row + 1, column=0, sticky="w")

    def _add_indicator(self, parent, row, name, with_label):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="ew", pady=1)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text=name, font=("Arial", 11, "bold")).grid(
            row=0, column=0, sticky="w")
        box = tk.Frame(frame, width=INDICATOR_SIZE, height=INDICATOR_SIZE,
                       background=RED, highlightthickness=1,
                       highlightbackground=GRAY)
        box.grid(row=0, column=1, sticky="e",
                 padx=(8, STATUS_INDICATOR_RIGHT_PAD))
        box.grid_propagate(False)
        self._indicators[name] = box
        if with_label:
            label = ttk.Label(frame, text="", font=("Arial", 9))
            label.grid(row=1, column=0, columnspan=2, sticky="w")
            self._indicator_labels[name] = label
        ttk.Separator(parent).grid(row=row + 1, column=0, sticky="ew", pady=2)
        return row + 2

    def _add_bar(self, parent, row, title, choices, height):
        ttk.Label(parent, text=title, font=("Arial", 11, "bold")).grid(
            row=row, column=0, sticky="w", pady=(2, 0))
        bar = ttk.Frame(parent)
        bar.grid(row=row + 1, column=0, sticky="w", pady=(2, 0))
        boxes = {}
        for column, (value, label) in enumerate(choices):
            boxes[value] = self._add_choice(bar, column, label, height)
        ttk.Separator(parent).grid(row=row + 2, column=0, sticky="ew", pady=2)
        return row + 3, boxes

    def _add_choice(self, parent, column, text, height):
        parent.columnconfigure(column, weight=1, uniform="choices")
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="ew", pady=1)
        frame.columnconfigure(0, weight=1)
        box = tk.Frame(frame, width=INDICATOR_SIZE, height=height,
                       background=GRAY, highlightthickness=1,
                       highlightbackground=GRAY)
        box.grid(row=0, column=0, padx=2)
        box.grid_propagate(False)
        ttk.Label(frame, text=text).grid(row=1, column=0)
        return box

    def _build_panels(self, parent):
        panels = ttk.Frame(parent)
        panels.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        panels.columnconfigure(0, weight=3)
        panels.columnconfigure(1, weight=3)
        panels.rowconfigure(0, weight=1)

        self.devices_text = self._text_panel(panels, "Input Devices", 0)
        self.devices_text.configure(
            font=_font_one_point_smaller(self.devices_text))
        self.devices_text.tag_configure(
            "device_title", foreground="#1c71d8")
        self.module_frame, self.module_text = self._text_panel(
            panels, "Module Info", 1, return_frame=True)
        self.module_text.configure(
            font=_font_one_point_smaller(self.module_text))
        self.arm_panel = ArmPanel(self.module_text)

    def _text_panel(self, parent, title, column, return_frame=False):
        frame = ttk.LabelFrame(parent, text=title, padding=8)
        frame.grid(row=0, column=column, sticky="nsew",
                   padx=(0, 8) if column == 0 else 0)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        text = tk.Text(frame, height=24, width=40, wrap="word", state="disabled")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        # Gentler wheel scrolling; Tk's default jumps five lines a notch.
        for sequence, units in (("<Button-4>", -2), ("<Button-5>", 2)):
            text.bind(sequence,
                      lambda _event, u=units: self._scroll_text(text, u))
        text.bind(
            "<MouseWheel>",
            lambda event: self._scroll_text(
                text, -2 if event.delta > 0 else 2))
        return (frame, text) if return_frame else text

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
                self._draw_sidebar(snap)
                self._set_devices_text(snap)
                self._draw_module_panel(telemetry, snap)
                self.life_page.update(snap)
                self.spectrometer.update(telemetry)
        except Exception:
            log.exception("GUI refresh error")
        self.root.after(REFRESH_PERIOD_MS, self._refresh)

    def _reset_display(self):
        """Clear the rover-derived status and module panels on stale data.

        The input-device text box keeps its last content because it
        describes local basestation state and is still useful when the
        rover has gone quiet.
        """
        for box in self._indicators.values():
            box.config(background=RED)
        for label in self._indicator_labels.values():
            label.config(text="")
        text, color = rover_status_style({})
        self._indicators["Rover Status"].config(background=color)
        self._indicator_labels["Rover Status"].config(text=text)
        for boxes in (self.speed_boxes, self.mode_boxes):
            for box in boxes.values():
                box.config(background=GRAY)
        self.comm_label.config(text="-")
        self.updates_label.config(text="Updates: 0")
        self.module_frame.config(text="Module Info")
        self._set_text(self.module_text, "Waiting for rover telemetry...")
        self.arm_panel.reset()
        page = getattr(self, "life_page", None)
        if page is not None:
            page.clear()
        page = getattr(self, "spectrometer", None)
        if page is not None:
            page.clear()
        self._module_view = "nothing"
        if not self.simulation:
            self._view_override = None
        if self.simulation and getattr(self, "_view_dropdown", None) is not None:
            # Keep the operator's simulation selection across a telemetry
            # gap or a Gazebo restart instead of snapping back to None.
            self._view_var.set(
                MODULE_LABELS[self._view_override or "nothing"])

    def _draw_sidebar(self, snap):
        telemetry = snap.get("telemetry", {})
        for percent, box in self.speed_boxes.items():
            box.config(background=BLUE if percent <= snap["drive_speed"] else GRAY)
        self._set_indicator("Reverse", snap.get("reverse"))

        confirmed_mode = telemetry.get("control_mode")
        for value, box in self.mode_boxes.items():
            color = GRAY
            if value == confirmed_mode:
                color = GREEN
            elif value == snap["auto_state"]:
                color = BLUE
            box.config(background=color)

        self._set_indicator("Arm Toggle", telemetry.get("arm_enabled"))
        self._set_indicator("Life Toggle", telemetry.get("life_enabled"))

        status_text, status_color = rover_status_style(telemetry)
        self._indicators["Rover Status"].config(background=status_color)
        self._indicator_labels["Rover Status"].config(text=status_text)

        mode = " (SIMULATION)" if snap.get("simulation") else ""
        self.comm_label.config(text=f"Connected{mode}")
        self.updates_label.config(text=f"Updates: {snap.get('updates', 0)}")

    def _set_indicator(self, name, on, on_color=GREEN):
        self._indicators[name].configure(background=on_color if on else RED)

    def _set_devices_text(self, snap):
        """Write the input-device panel, coloring each device title."""
        content = self._devices_content(snap)
        self._set_text(self.devices_text, content)
        widget = self.devices_text
        widget.tag_remove("device_title", "1.0", "end")
        for index, line in enumerate(content.splitlines(), start=1):
            if line.endswith(":") and not line.startswith(" "):
                widget.tag_add("device_title", f"{index}.0", f"{index}.end")

    def _devices_content(self, snap):
        lines = []
        states = snap.get("states", {})
        for info in snap.get("devices", {}).values():
            lines.append(f"{info['name']}:")
            state = states.get(info["type"], {})
            if info.get("type") == CONSTANTS.XBOX.NAME:
                lines.extend(self._xbox_table(state, snap.get("raw_sticks")))
            else:
                for signal, value in state.items():
                    lines.append(f"    {signal}: {value}")
            lines.append("")
        if snap.get("spacemouse") is not None:
            lines.append("SpaceMouse:")
            lines.extend(self._spacemouse_table(snap["spacemouse"]))
            lines.append("")
        # The keyboard readout only lists keys currently in use; it never
        # spells out what each key does.
        if (self._module_view == "life"
                and snap.get("keyboard") is not None):
            keys = [Keyboard.key_for_life(signal)
                    for signal, state in snap["keyboard"].items()
                    if state in (JUST_PRESSED, HELD)]
            lines.extend(keyboard_key_lines(keys))
            lines.append("")
        if (self._module_view == "arm"
                and snap.get("arm_keyboard") is not None):
            lines.extend(arm_keyboard_lines(snap["arm_keyboard"]))
            lines.append("")
        return "\n".join(lines) if lines else "No input devices connected\n"

    @staticmethod
    def _xbox_table(state: dict, raw_sticks=None) -> list[str]:
        """Bordered Xbox readout: stick axes then Left/Right button pairs."""
        left_stick, right_stick = XBOX_STICK_SIGNALS
        rows = [
            ("Signal", state.get(left_stick, "-"),
             state.get(right_stick, "-")),
        ]
        if raw_sticks is not None:
            rows.append((
                "Sticks",
                f"{raw_sticks.get(left_stick, 0.0):+.2f}",
                f"{raw_sticks.get(right_stick, 0.0):+.2f}",
            ))
        rows.extend(
            (label, "X" if state.get(left) else "-",
             "X" if state.get(right) else "-")
            for label, left, right in XBOX_TABLE_ROWS
        )
        return text_table(("Axis", "Left", "Right"), rows)

    @staticmethod
    def _spacemouse_table(state: dict) -> list[str]:
        """Bordered SpaceMouse readout with axis rows and x/y/z columns."""
        rows = (
            ("Trans", state.get("x", 0), state.get("y", 0),
             state.get("z", 0)),
            ("Rot", state.get("rx", 0), state.get("ry", 0),
             state.get("rz", 0)),
        )
        lines = text_table(("Axis", "X", "Y", "Z"), rows)
        if "buttons" in state:
            lines.append(f"    buttons: {state['buttons']}")
        return lines

    def _draw_module_panel(self, telemetry, snap=None):
        view = self._pick_module_view(telemetry)
        self.module_frame.config(text=f"{MODULE_LABELS[view]} Module")
        if view == "nothing":
            self._set_text(
                self.module_text,
                "" if telemetry else "Waiting for rover telemetry...")
            return
        if view == "arm":
            self.arm_panel.draw(telemetry, snap)
            return
        if view == "life":
            self._set_text(
                self.module_text,
                "Life Detection controls are on the "
                "Life Detection page.\n")
            return
        rows = [f"{key}: {self._format_telemetry(key, value)}"
                for key, value in telemetry.items()
                if key in MODULE_SIGNALS[view]]
        body = "\n".join(rows) if rows else "Waiting for module data..."
        header = f"{MODULE_LABELS[view]} Data ({self._freshness(telemetry)}):"
        self._set_text(self.module_text, f"{header}\n\n{body}\n")

    @staticmethod
    def _format_telemetry(key, value):
        if key in ARM_ANGLE_KEYS:
            try:
                return f"{float(value) / 100.0:.1f} deg"
            except (TypeError, ValueError):
                return value
        return value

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

    @staticmethod
    def _freshness(telemetry):
        received_at = telemetry.get("_received_at")
        if not isinstance(received_at, (int, float)):
            return "no packets yet"
        age = max(0.0, time.time() - received_at)
        stamp = time.strftime("%H:%M:%S", time.localtime(received_at))
        return f"last packet {stamp} (live)" if age < 1.0 else \
               f"last packet {stamp} ({age:.1f}s ago)"

    def _set_text(self, widget, content):
        """Rewrite a text widget only when content changed, keeping scroll."""
        if getattr(widget, "_last_content", None) == content:
            return
        widget._last_content = content
        # Track the top visible line, not the scroll fraction: the content
        # height changes as telemetry values grow or wrap, and restoring a
        # fraction lands on the wrong line (or clamps to the top).
        top = widget.index("@0,0")
        stick = widget.yview()[1] >= 0.999
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", content)
        widget.config(state="disabled")
        if stick:
            widget.yview_moveto(1.0)
        else:
            widget.yview(top)

    @staticmethod
    def _scroll_text(widget, units):
        """Gentler wheel scrolling for the read-only panels."""
        widget.yview_scroll(units, "units")
        return "break"

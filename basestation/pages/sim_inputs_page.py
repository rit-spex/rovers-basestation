# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : sim_inputs_page.py
# purpose       : notebook page for the simulated input controls
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Sim Inputs page: on-screen controls for the simulated devices.

The device models and the UDP control channel live in
``simulated_input_devices``.  This page owns the tab layout and builds the
controls once the device bundle attaches to the display.
"""

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # headless machine
    tk = None
    ttk = None

from basestation.devices.keyboard import (ARM_KEY_MAP, ARM_NUMBER_MAP, LIFE_KEYS)
from basestation.devices.keyboard import LIFE_SIGNALS
from basestation.protocol import CONSTANTS
from basestation.devices.simulated_input_devices import SPACEMOUSE_AXES

# Keyboard key label -> protocol signal, for highlighting mapped keycaps.
KEYBOARD_LABELS = {label.upper(): signal
                   for signal, label in LIFE_KEYS.items()}

# Arm key label -> semantic action, from invKin202627 bindings.
ARM_KEYBOARD_LABELS = {code.removeprefix("KEY_").title(): action
                       for code, action in ARM_KEY_MAP.items()}
ARM_NUMBER_KEYS = {code.removeprefix("KEY_"): index
                   for code, index in ARM_NUMBER_MAP.items()
                   if code in ("KEY_1", "KEY_2", "KEY_3",
                               "KEY_4", "KEY_5")}

# On-screen nav keys that synthesize SpaceMouse axes for jogging.
# Up/Down are gripper actions and come from ARM_KEYBOARD_LABELS.
ARM_JOG_LABELS = {
    "Left": ("rz", 1),
    "Right": ("rz", -1),
}


class SimInputsPage:
    """Notebook page that hosts the SimulatorWindow controls."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent)
        self.panel = None

    def build(self, gamepads, spacemouse, keyboard):
        """Create the controls once and return the SimulatorWindow."""
        if self.panel is None:
            self.panel = SimulatorWindow(
                self.frame, gamepads, spacemouse, keyboard)
        return self.panel


class SimulatorWindow:
    """On-screen controls for every simulated device."""

    def __init__(self, parent, gamepads, spacemouse, keyboard):
        self.gamepads = gamepads
        self.spacemouse = spacemouse
        self.keyboard = keyboard
        self._mode = "nothing"
        self._xbox_vars = {}
        self._n64_vars = {}
        self._sm_scales = {}

        self.window = parent
        self.keyboard.bind_tkinter(self.window)

        options = ttk.Frame(self.window, padding=(8, 8, 8, 0))
        options.pack(fill="x")
        self._n64_var = tk.BooleanVar(
            value=getattr(gamepads, "n64_enabled", False))
        ttk.Checkbutton(
            options, text="Enable simulated N64", variable=self._n64_var,
            command=self._toggle_n64).pack(side="left")

        notebook = ttk.Notebook(self.window)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self._notebook = notebook
        self._xbox_tab = self._build_xbox(notebook)
        notebook.add(self._xbox_tab, text="Xbox")
        self._n64_tab = self._build_n64(notebook)
        notebook.add(self._n64_tab, text="N64")
        if hasattr(spacemouse, "set_axis"):
            notebook.add(self._build_spacemouse(notebook), text="SpaceMouse")
        else:
            real = ttk.Frame(notebook, padding=8)
            ttk.Label(
                real,
                text="Using the physical SpaceMouse over HID.\n"
                     "Move the puck to send axes; the device readout shows "
                     "its button state.",
            ).pack(anchor="w")
            notebook.add(real, text="SpaceMouse")
        self._keyboard_tab = self._build_keyboard(notebook)
        notebook.add(self._keyboard_tab, text="Keyboard")
        self._apply_n64_state()
        self._apply_mode()

    # mode -------------------------------------------------------------

    def _toggle_n64(self):
        enabled = self._n64_var.get()
        if hasattr(self.gamepads, "set_n64_enabled"):
            self.gamepads.set_n64_enabled(enabled)
        self._apply_n64_state()

    def _apply_n64_state(self):
        enabled = getattr(self.gamepads, "n64_enabled", self._n64_var.get())
        state = "normal" if enabled else "disabled"
        try:
            self._notebook.tab(self._n64_tab, state=state)
        except tk.TclError:
            return
        if state == "disabled" and \
                self._notebook.select() == str(self._n64_tab):
            self._notebook.select(self._xbox_tab)

    def set_mode(self, mode):
        """Show keyboard settings for the selected mode."""
        self._mode = mode
        self.keyboard.set_mode(mode)
        self._apply_mode()

    def _apply_mode(self):
        state = "normal" if self._mode in ("life", "arm") else "disabled"
        try:
            self._notebook.tab(self._keyboard_tab, state=state)
        except tk.TclError:
            return
        if state == "disabled" and \
                self._notebook.select() == str(self._keyboard_tab):
            self._notebook.select(self._xbox_tab)
        self._refresh_keyboard_bindings()

    # helpers ----------------------------------------------------------

    @staticmethod
    def _scale(parent, label, low, high, command, resolution=0.05):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label, width=8).pack(side="left")
        scale = tk.Scale(row, from_=low, to=high, orient="horizontal",
                         resolution=resolution, length=360, command=command)
        scale.set(0)
        scale.pack(side="left", fill="x", expand=True)
        return scale

    @staticmethod
    def _grid_scale(parent, label, low, high, command, row, column,
                    resolution=0.05, length=140):
        """One gridded label-over-slider cell."""
        cell = ttk.Frame(parent)
        cell.grid(row=row, column=column, sticky="ew", padx=4, pady=3)
        cell.columnconfigure(0, weight=1)
        ttk.Label(cell, text=label, anchor="center").grid(
            row=0, column=0, sticky="ew")
        scale = tk.Scale(
            cell, from_=low, to=high, orient="horizontal",
            resolution=resolution, length=length, command=command)
        scale.set(0)
        scale.grid(row=1, column=0, sticky="ew")
        return scale

    def _checkbutton(self, parent, text, command, store=None, key=None):
        var = tk.BooleanVar(value=False)
        if store is not None:
            store[key] = var
        ttk.Checkbutton(parent, text=text, variable=var, command=command).pack(
            side="left", padx=2)
        return var

    # Xbox -------------------------------------------------------------

    def _build_xbox(self, parent):
        frame = ttk.Frame(parent, padding=8)
        sticks = ttk.LabelFrame(frame, text="Sticks", padding=6)
        sticks.pack(fill="x")
        self._scale(sticks, "Left Y",
                    -1.0, 1.0, lambda v: self.gamepads.set_stick("AXIS_LY", v))
        self._scale(sticks, "Right Y",
                    -1.0, 1.0, lambda v: self.gamepads.set_stick("AXIS_RY", v))

        buttons = ttk.LabelFrame(frame, text="Buttons / triggers", padding=6)
        buttons.pack(fill="x", pady=(8, 0))
        for signal, label in (("A", "A"), ("B", "B"), ("X", "X"), ("Y", "Y"),
                              ("LEFT_BUMPER", "LB"), ("RIGHT_BUMPER", "RB")):
            self._checkbutton(
                buttons, label,
                lambda s=signal, v=None: self.gamepads.set_button(
                    s, self._xbox_vars[s].get()),
                self._xbox_vars, signal)
        for signal, label in (("AXIS_LT", "LT"), ("AXIS_RT", "RT")):
            self._checkbutton(
                buttons, label,
                lambda s=signal: self.gamepads.set_trigger(
                    s, self._xbox_vars[s].get()),
                self._xbox_vars, signal)

        modes = ttk.LabelFrame(frame, text="Drive mode", padding=6)
        modes.pack(fill="x", pady=(8, 0))
        reverse = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            modes, text="Reverse", variable=reverse,
            command=lambda: self.gamepads.set_reverse(reverse.get())
        ).grid(row=0, column=0, sticky="w", padx=4)
        ttk.Label(modes, text="Speed %").grid(row=0, column=1, sticky="e")
        speed = tk.Spinbox(modes, from_=0, to=100, increment=25, width=6,
                           command=lambda: self.gamepads.set_drive_speed(
                               int(float(speed.get()))))
        speed.delete(0, "end")
        speed.insert(0, str(self.gamepads.drive_speed))
        speed.grid(row=0, column=2, padx=4)
        ttk.Label(modes, text="Auto state").grid(row=1, column=0, sticky="w",
                                                 padx=4, pady=(6, 0))
        auto = tk.Spinbox(modes, from_=CONSTANTS.AUTO_STATE.MIN,
                          to=CONSTANTS.AUTO_STATE.MAX, width=6,
                          command=lambda: self.gamepads.set_auto_state(
                              int(float(auto.get()))))
        auto.delete(0, "end")
        auto.insert(0, str(self.gamepads.auto_state))
        auto.grid(row=1, column=2, padx=4, pady=(6, 0), sticky="w")
        return frame

    # N64 --------------------------------------------------------------

    def _build_n64(self, parent):
        frame = ttk.Frame(parent, padding=8)
        groups = (
            ("Face", ("A", "B")),
            ("Shoulders", ("L", "R", "Z")),
            ("C buttons", ("C_UP", "C_DOWN", "C_LEFT", "C_RIGHT")),
            ("D-pad", ("DP_UP", "DP_DOWN", "DP_LEFT", "DP_RIGHT")),
        )
        for title, signals in groups:
            box = ttk.LabelFrame(frame, text=title, padding=6)
            box.pack(fill="x", pady=4)
            for signal in signals:
                self._checkbutton(
                    box, signal,
                    lambda s=signal: self.gamepads.set_n64_button(
                        s, self._n64_vars[s].get()),
                    self._n64_vars, signal)
        return frame

    # SpaceMouse -------------------------------------------------------

    def _build_spacemouse(self, parent):
        frame = ttk.Frame(parent, padding=8)
        axes = ttk.LabelFrame(frame, text="6DOF axes (raw counts)", padding=6)
        axes.pack(fill="x")
        for column in range(3):
            axes.columnconfigure(column, weight=1)
        # 2x3 grid: translation (x, y, z) on top, rotation (rx, ry, rz) below.
        for index, axis in enumerate(SPACEMOUSE_AXES):
            row, column = divmod(index, 3)
            self._sm_scales[axis] = self._grid_scale(
                axes, axis, -1000, 1000,
                lambda v, a=axis: self.spacemouse.set_axis(a, int(float(v))),
                row, column, resolution=10)
        buttons = ttk.LabelFrame(frame, text="Buttons", padding=6)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Label(buttons, text="Bitmask (0-16777215)").pack(side="left")
        mask = tk.Spinbox(buttons, from_=0, to=0xFFFFFF, width=10,
                          command=lambda: self.spacemouse.set_buttons(
                              int(float(mask.get()))))
        mask.delete(0, "end")
        mask.insert(0, "0")
        mask.pack(side="left", padx=6)
        ttk.Button(buttons, text="Zero all",
                   command=self._zero_spacemouse).pack(side="left", padx=6)
        return frame

    def _zero_spacemouse(self):
        self.spacemouse.zero()
        for scale in self._sm_scales.values():
            scale.set(0)

    # Keyboard ---------------------------------------------------------

    @staticmethod
    def _key_button(parent, label):
        """One neutral keycap; _refresh_keyboard_bindings() activates it."""
        return tk.Button(parent, text=label, takefocus=0, bd=2,
                         relief="raised", font=("TkDefaultFont", 8),
                         padx=1, pady=1, state="disabled", bg="#f2f2f2",
                         disabledforeground="#8a8a8a")

    def _add_key_row(self, parent, row, keys, mapped=True):
        """Lay out one row of (label, units[, rowspan]) keycaps."""
        column = 0
        for key in keys:
            label, units = key[0], key[1]
            rowspan = key[2] if len(key) > 2 else 1
            if label:
                button = self._key_button(parent, label)
                self._key_buttons.setdefault(label, []).append(button)
                button.grid(row=row, column=column, columnspan=units,
                            rowspan=rowspan, sticky="nsew", padx=1, pady=1)
            column += units

    @staticmethod
    def _clear_key_button(button):
        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>",
                         "<Shift-ButtonPress-1>",
                         "<Shift-ButtonRelease-1>"):
            button.unbind(sequence)
        button.configure(state="disabled", bg="#f2f2f2",
                         disabledforeground="#8a8a8a")

    @staticmethod
    def _enable_key_button(button):
        button.configure(state="normal", bg="#dcecff",
                         activebackground="#b8d8ff", fg="#083b66")

    def _refresh_keyboard_bindings(self):
        """Highlight and bind keys for the active mode."""
        if not hasattr(self, "_key_buttons"):
            return
        for buttons in self._key_buttons.values():
            for button in buttons:
                self._clear_key_button(button)

        # Enter is a global operator key (heartbeat E-STOP re-arm), so it is
        # live in every mode, including when no module is selected.
        for button in self._key_buttons.get("Enter", ()):
            self._enable_key_button(button)
            button.bind(
                "<ButtonPress-1>",
                lambda _event: self.keyboard.press_operator("enter"))
            button.bind(
                "<ButtonRelease-1>",
                lambda _event: self.keyboard.release_operator("enter"))

        # Esc is also global: hold it down to mute all rover transmission.
        for button in self._key_buttons.get("Esc", ()):
            self._enable_key_button(button)
            button.bind(
                "<ButtonPress-1>",
                lambda _event: self.keyboard.press_comms_mute("sim"))
            button.bind(
                "<ButtonRelease-1>",
                lambda _event: self.keyboard.release_comms_mute("sim"))

        if self._mode == "life":
            self._keyboard_hint.config(
                text="Blue keys send life-detection commands; grey keys "
                     "are visual placeholders. Hold 1-9 / 0 for pumps 1-10 "
                     "at 100%; release for 0%. F1 selects the next "
                     "spectrometer profile.")
            for label, signal in KEYBOARD_LABELS.items():
                for button in self._key_buttons.get(label, ()):
                    self._enable_key_button(button)
                    button.bind(
                        "<ButtonPress-1>",
                        lambda _event, s=signal: self.keyboard.press(s))
                    button.bind(
                        "<ButtonRelease-1>",
                        lambda _event, s=signal: self.keyboard.release(s))
        elif self._mode == "arm":
            self._keyboard_hint.config(
                text="Blue keys send arm commands. "
                     "F flip, H home, V PnP, P planar, "
                     "G guide, I pos lock, O ori lock, L locks all joints, "
                     "C cobot, T typing, Q calibrate, "
                     "R rest (future), S solenoid, Z zenith. Shift+1-5 homes "
                     "one joint; 1-5 toggles its lock. Hold Left/Right to "
                     "jog the base; Up/Down drive the gripper. "
                     "PageUp/PageDown cycle the basestation pages.")
            for label, action in ARM_KEYBOARD_LABELS.items():
                for button in self._key_buttons.get(label, ()):
                    self._enable_key_button(button)
                    button.bind(
                        "<ButtonPress-1>",
                        lambda _event, a=action: self.keyboard.press_arm(a))
                    button.bind(
                        "<ButtonRelease-1>",
                        lambda _event, a=action: self.keyboard.release_arm(a))
            for label, index in ARM_NUMBER_KEYS.items():
                for button in self._key_buttons.get(label, ()):
                    self._enable_key_button(button)
                    button.bind(
                        "<ButtonPress-1>",
                        lambda _event, i=index: self.keyboard.press_arm(
                            f"toggle_joint_lock:{i}"))
                    button.bind(
                        "<ButtonRelease-1>",
                        lambda _event, i=index: self.keyboard.release_arm(
                            f"toggle_joint_lock:{i}"))
                    button.bind(
                        "<Shift-ButtonPress-1>",
                        lambda _event, i=index: self.keyboard.press_arm(
                            f"home_joint:{i}"))
                    button.bind(
                        "<Shift-ButtonRelease-1>",
                        lambda _event, i=index: self.keyboard.release_arm(
                            f"home_joint:{i}"))
            for label, (axis, sign) in ARM_JOG_LABELS.items():
                for button in self._key_buttons.get(label, ()):
                    self._enable_key_button(button)
                    button.bind(
                        "<ButtonPress-1>",
                        lambda _event, a=axis, s=sign:
                            self.keyboard.press_jog(a, s))
                    button.bind(
                        "<ButtonRelease-1>",
                        lambda _event, a=axis, s=sign:
                            self.keyboard.release_jog(a, s))
        else:
            self._keyboard_hint.config(
                text="Select Arm or Life Detection mode to use the keyboard.")
        # Force a redraw so keycap labels appear when the tab is first shown.
        self.window.update_idletasks()

    def _build_keyboard(self, parent):
        frame = ttk.Frame(parent, padding=8)
        self._key_buttons = {}

        header = ttk.Frame(frame)
        header.pack(fill="x", pady=(0, 6))
        self._keyboard_hint = ttk.Label(header, text="")
        self._keyboard_hint.pack(side="left")
        ttk.Button(header, text="Release all",
                   command=self._release_all_keys).pack(side="right")

        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        main = ttk.Frame(body)
        main.grid(row=0, column=0, sticky="nsew")
        for column in range(64):
            main.grid_columnconfigure(column, weight=1, uniform="mainkey")
        for row in range(6):
            main.grid_rowconfigure(row, weight=1)

        self._add_key_row(main, 0, (
            [("Esc", 4)]
            + [(f"F{n}", 4) for n in range(1, 13)]
            + [("PrtSc", 4), ("ScrLk", 4), ("Pause", 4)]
        ), mapped=False)

        self._add_key_row(main, 1, (
            [("`", 4)]
            + [(str(d), 4) for d in range(1, 10)]
            + [("0", 4), ("-", 4), ("=", 4), ("Backspace", 8)]
        ))
        self._add_key_row(main, 2, (
            [("Tab", 6)]
            + [(letter, 4) for letter in "QWERTYUIOP"]
            + [("[", 4), ("]", 4), ("\\", 6)]
        ))
        self._add_key_row(main, 3, (
            [("Caps", 7)]
            + [(letter, 4) for letter in "ASDFGHJKL"]
            + [(";", 4), ("'", 4), ("Enter", 9)]
        ))
        self._add_key_row(main, 4, (
            [("Shift", 8)]
            + [(letter, 4) for letter in "ZXCVBNM"]
            + [(",", 4), (".", 4), ("/", 4), ("Shift", 12)]
        ))
        self._add_key_row(main, 5, (
            [("Ctrl", 5), ("Win", 5), ("Alt", 5), ("Space", 25),
             ("Alt", 5), ("Win", 5), ("Menu", 5), ("Ctrl", 5)]
        ))

        nav = ttk.Frame(body)
        nav.grid(row=0, column=1, sticky="ns", padx=(12, 0))
        for column in range(3):
            nav.grid_columnconfigure(column, weight=1, uniform="navkey",
                                     minsize=36)
        for row in range(4):
            nav.grid_rowconfigure(row, weight=1)
        for row, keys in enumerate((
            [("Ins", 1), ("Home", 1), ("PgUp", 1)],
            [("Del", 1), ("End", 1), ("PgDn", 1)],
            [("", 1), ("Up", 1), ("", 1)],
            [("Left", 1), ("Down", 1), ("Right", 1)],
        )):
            self._add_key_row(nav, row, keys, mapped=False)

        numpad = ttk.Frame(body)
        numpad.grid(row=0, column=2, sticky="ns", padx=(12, 0))
        for column in range(4):
            numpad.grid_columnconfigure(column, weight=1, uniform="numpadkey",
                                        minsize=36)
        for row in range(5):
            numpad.grid_rowconfigure(row, weight=1)
        for row, keys in enumerate((
            [("NumLk", 1), ("/", 1), ("*", 1), ("-", 1)],
            [("7", 1), ("8", 1), ("9", 1), ("+", 1, 2)],
            [("4", 1), ("5", 1), ("6", 1)],
            [("1", 1), ("2", 1), ("3", 1), ("Enter", 1, 2)],
            [("0", 2), (".", 1)],
        )):
            self._add_key_row(numpad, row, keys, mapped=False)

        return frame

    def _release_all_keys(self):
        for signal in LIFE_SIGNALS:
            self.keyboard.release(signal)
        self.keyboard.release_all_arm()

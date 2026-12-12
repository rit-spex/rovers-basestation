# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : gui_life_elements.py
# purpose       : Life Detection page and panel rendering (mechanism,
#                 pump, environment and spectrometer tables + key chips)
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life-detection rendering for the basestation.

The rover's ``life_detection`` packet is a long list of flat values, so the
display groups them into operator-facing tables instead of printing one
``signal: value`` row per field.  The dedicated Life Detection page puts
the scooper/auger controls on the left and the carousel/pump/environment
readouts on the right.  Number keys 1-9 and 0 command pumps 1-10 at full
output while held and release them to zero.
"""

import time

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk
except ImportError:
    tk = None
    tkfont = None
    ttk = None

from basestation.gui_arm_elements import text_table
from basestation.keyboard import HELD, JUST_PRESSED

DC_PUMP_COUNT = 8
STEPPER_PUMP_COUNT = 2
PUMP_COUNT = DC_PUMP_COUNT + STEPPER_PUMP_COUNT
PUMP_SIGNALS = tuple(
    f"pump_{number}_run" for number in range(1, PUMP_COUNT + 1))
TEMP_KEYS = tuple(f"temp_{number}_deg_f" for number in range(1, 9))
LIFE_TELEMETRY_KEYS = frozenset((
    "current_cuvette", "auger_lift_height_mm", "wiper_angle_centideg",
    "scooper_arm_1_angle_centideg", "scooper_arm_2_angle_centideg",
    "limit_switch_1", "limit_switch_2", "limit_switch_3",
    "auger_limit_switch", "pump_bitmask", "pump_duty",
    "ultrasonic_cm", "humidity_pct", "heater_on", "heater_temp_deg_f",
    "halogen_on", "spec_result", "spec_peak_nm", "spec_peak_counts",
    "spec_state", "fault_flags", *TEMP_KEYS,
))

# Two key/label chips per row.  Keep labels short enough for the text
# panels, which are about thirty-five characters wide.
SCOOPER_ACTION_GROUPS = (
    ("Scoopers", (
        ("Q", "Scoop1 +", "scooper_arm_1_fwd"),
        ("A", "Scoop1 -", "scooper_arm_1_rev"),
        ("F", "Scoop2 +", "scooper_arm_2_fwd"),
        ("G", "Scoop2 -", "scooper_arm_2_rev"),
        ("T", "Lift1 Up", "scooper_lift_1_up"),
        ("Y", "Lift1 Dn", "scooper_lift_1_down"),
        ("U", "Lift2 Up", "scooper_lift_2_up"),
        ("I", "Lift2 Dn", "scooper_lift_2_down"),
    )),
    ("Auger / Wiper", (
        ("E", "Auger +", "auger_fwd"),
        ("D", "Auger -", "auger_rev"),
        ("W", "Auger Up", "auger_lift_up"),
        ("S", "Auger Dn", "auger_lift_down"),
        ("H", "Auger Home", "auger_lift_home"),
        ("O", "Wiper CW", "wiper_cw"),
        ("P", "Wiper CCW", "wiper_ccw"),
        ("K", "Wiper Home", "wiper_home"),
    )),
)
PUMP_ACTION_GROUP = (
    "Pumps 1-8 / Steppers 9-10",
    tuple(
        (str(number % 10),
         f"Stepper {number - DC_PUMP_COUNT}"
         if number > DC_PUMP_COUNT else f"Pump {number}",
         signal)
        for number, signal in enumerate(PUMP_SIGNALS, start=1)),
)
CAROUSEL_ACTION_GROUPS = (
    ("Carousel", (
        ("R", "Caro +", "carousel_next"),
        ("J", "Caro -", "carousel_prev"),
        ("L", "Caro Home", "carousel_home"),
    )),
    ("Heater / Spectrometer", (
        ("B", "Heater", "heater_toggle"),
        ("V", "Halogen", "halogen_toggle"),
        ("Z", "Spec Test", "spec_test"),
        ("X", "Spec Dark", "spec_dark"),
        ("C", "Spec Abort", "spec_abort"),
        ("F1", "Profile", "spec_profile_next"),
    )),
)
LEFT_ACTION_GROUPS = SCOOPER_ACTION_GROUPS
MIDDLE_ACTION_GROUPS = (PUMP_ACTION_GROUP,)
RIGHT_ACTION_GROUPS = CAROUSEL_ACTION_GROUPS
ACTION_GROUPS = (LEFT_ACTION_GROUPS + MIDDLE_ACTION_GROUPS
                 + RIGHT_ACTION_GROUPS)
ACTION_COLUMN_WIDTH = 15
STATUS_WAITING = "Waiting for life-detection telemetry"


def life_ready(telemetry: dict) -> bool:
    """True once the rover has sent a life-detection telemetry packet."""
    return any(key in telemetry for key in LIFE_TELEMETRY_KEYS)


def life_status_text(telemetry: dict) -> str:
    """Header status line for the Life Detection page."""
    if not life_ready(telemetry):
        return STATUS_WAITING
    if telemetry.get("rover_estop"):
        return "E-STOP active - outputs inhibited"
    if not telemetry.get("life_enabled"):
        return "Life Detection disabled - outputs inhibited"
    received = telemetry.get("_received_at")
    if not isinstance(received, (int, float)):
        return "Live"
    age = int(max(0.0, time.time() - received))
    stamp = time.strftime("%H:%M:%S", time.localtime(received))
    return f"Live | last packet {stamp} ({age}s)"


def pump_is_on(bitmask, number: int) -> bool:
    """True when pump ``number`` (1-based) is on in the telemetry bitmask."""
    try:
        bitmask = int(bitmask)
    except (TypeError, ValueError):
        return False
    return bool(bitmask & (1 << (number - 1)))


def _int_value(telemetry, key, default=0):
    try:
        return int(telemetry.get(key, default) or 0)
    except (TypeError, ValueError):
        return default


def _centidegree_value(telemetry, key):
    try:
        return f"{float(telemetry.get(key)) / 100.0:.1f}"
    except (TypeError, ValueError):
        return "--"


def _switch_text(on) -> str:
    return "[x]" if on else "[ ]"


def _pump_table(telemetry) -> list[str]:
    """Eight DC pumps in two four-column bands, values are percent."""
    bitmask = telemetry.get("pump_bitmask", 0)
    values = [
        "100" if pump_is_on(bitmask, number) else "0"
        for number in range(1, DC_PUMP_COUNT + 1)
    ]
    return text_table(("PUMP", "P1", "P2", "P3", "P4"), (
        ("1-4", *values[:4]),
        ("5-8", *values[4:]),
    ), indent="", min_width=3, compact_first=True)


def _temperature_lines(telemetry) -> list[str]:
    """Two four-column bands for the eight temperature probes."""
    values = [str(_int_value(telemetry, key)) for key in TEMP_KEYS]
    return text_table(("TEMP", "T1", "T2", "T3", "T4"), (
        ("1-4", *values[:4]),
        ("5-8", *values[4:]),
    ), indent="", min_width=3, compact_first=True)


class LifePanel:
    """Render Life Detection telemetry into one Text widget.

    ``section`` selects the page column: ``left`` shows the scooper, auger
    and wiper controls; ``middle`` shows the reservoir pumps and
    temperatures; ``right`` shows carousel, environment and spectrometer.
    ``all`` keeps the old single-panel layout for tests and fallback use.
    """

    def __init__(self, widget, section="all"):
        configure_life_tags(widget)
        self.widget = widget
        self.section = section
        self._last_state = None

    def reset(self):
        self._last_state = None

    def draw(self, telemetry, snap=None):
        snap = snap or {}
        if not life_ready(telemetry):
            self._draw_not_ready()
            return

        key_state = snap.get("keyboard") or {}
        active = {signal for signal, state in key_state.items()
                  if state in (JUST_PRESSED, HELD)}
        received = telemetry.get("_received_at")
        age_bucket = (int(max(0.0, time.time() - received))
                      if isinstance(received, (int, float)) else None)
        state_key = (
            self.section,
            tuple(telemetry.get(key) for key in sorted(LIFE_TELEMETRY_KEYS)),
            tuple(sorted(active)),
            age_bucket,
        )
        if self._last_state == state_key:
            return
        self._last_state = state_key

        widget = self.widget
        top = widget.index("@0,0")
        stick = widget.yview()[1] >= 0.999
        widget.config(state="normal")
        widget.delete("1.0", "end")

        if self.section == "all":
            self._insert_status(widget, telemetry)
            self._insert_actions(widget, active, ACTION_GROUPS)

        if self.section in ("all", "left"):
            self._insert_left(widget, telemetry, active)
        if self.section in ("all", "middle"):
            self._insert_middle(widget, telemetry, active)
        if self.section in ("all", "right"):
            self._insert_right(widget, telemetry, active)

        if self.section == "all":
            widget.insert("end", "LIFE TELEMETRY: LIVE", ("life_live",))
            widget.insert("end", "\n", ("life_text",))
            widget.insert("end", last_life_packet_line(telemetry) + "\n",
                          ("life_group",))

        widget.config(state="disabled")
        if stick:
            widget.yview_moveto(1.0)
        else:
            widget.yview(top)

    @staticmethod
    def _insert_status(widget, telemetry):
        if telemetry.get("rover_estop"):
            widget.insert(
                "end", "E-STOP active: life outputs inhibited\n",
                ("life_error",))
        elif not telemetry.get("life_enabled"):
            widget.insert(
                "end", "Life Detection disabled: outputs inhibited\n",
                ("life_off",))

    def _insert_left(self, widget, telemetry, active):
        self._insert_actions(widget, active, LEFT_ACTION_GROUPS)
        widget.insert("end", "SCOOPERS / AUGER\n", ("life_group",))
        rows = (
            ("Scoop 1",
             _centidegree_value(telemetry,
                                "scooper_arm_1_angle_centideg"), "deg"),
            ("Scoop 2",
             _centidegree_value(telemetry,
                                "scooper_arm_2_angle_centideg"), "deg"),
            ("Auger", _int_value(telemetry, "auger_lift_height_mm"), "mm"),
            ("Wiper",
             _centidegree_value(telemetry, "wiper_angle_centideg"), "deg"),
            ("Limit 1", _switch_text(telemetry.get("limit_switch_1")), ""),
            ("Limit 2", _switch_text(telemetry.get("limit_switch_2")), ""),
            ("Limit 3", _switch_text(telemetry.get("limit_switch_3")), ""),
            ("Auger LS",
             _switch_text(telemetry.get("auger_limit_switch")), ""),
        )
        for line in text_table(("ITEM", "VALUE", "UNITS"), rows,
                               min_width=4):
            widget.insert("end", line + "\n", ("life_text",))

    def _insert_middle(self, widget, telemetry, active):
        self._insert_actions(widget, active, MIDDLE_ACTION_GROUPS)

        widget.insert("end", "RESERVOIR / PUMPS 1-8 (%)\n",
                      ("life_group",))
        for line in _pump_table(telemetry):
            widget.insert("end", line + "\n", ("life_text",))
        widget.insert(
            "end", "  Hold 1-8: DC pump at 100%\n", ("life_off",))
        widget.insert("end", "  Hold 9/0: stepper run\n", ("life_off",))
        widget.insert("end", "  Release: 0%\n", ("life_off",))
        widget.insert("end", "\n", ("life_text",))

        widget.insert("end", "TEMPERATURES (F)\n", ("life_group",))
        for line in _temperature_lines(telemetry):
            widget.insert("end", line + "\n", ("life_text",))

    def _insert_right(self, widget, telemetry, active):
        self._insert_actions(widget, active, RIGHT_ACTION_GROUPS)

        widget.insert("end", "CAROUSEL / ENV / SPEC\n", ("life_group",))
        rows = (
            ("Cuvette", _int_value(telemetry, "current_cuvette"), ""),
            ("Humidity", _int_value(telemetry, "humidity_pct"), "%"),
            ("Ultrasonic", _int_value(telemetry, "ultrasonic_cm"), "cm"),
            ("Pump duty", _int_value(telemetry, "pump_duty"), "%"),
            ("Heater", "ON" if telemetry.get("heater_on") else "OFF", ""),
            ("Heat temp", _int_value(telemetry, "heater_temp_deg_f"), "F"),
            ("Halogen",
             "ON" if telemetry.get("halogen_on") else "OFF", ""),
            ("Faults", f"0x{_int_value(telemetry, 'fault_flags'):04X}", ""),
            ("Spec state", _int_value(telemetry, "spec_state"), ""),
            ("Spec result", _int_value(telemetry, "spec_result"), ""),
            ("Peak", _int_value(telemetry, "spec_peak_nm"), "nm"),
            ("Peak counts",
             _int_value(telemetry, "spec_peak_counts"), ""),
        )
        for line in text_table(("ITEM", "VALUE", "UNITS"), rows,
                               min_width=4):
            widget.insert("end", line + "\n", ("life_text",))

    def _draw_not_ready(self):
        state_key = ("not_ready", self.section)
        if self._last_state == state_key:
            return
        self.reset()
        self._last_state = state_key

        widget = self.widget
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", "LIFE DETECTION NOT READY\n",
                      ("life_missing",))
        widget.insert("end", STATUS_WAITING + "\n", ("life_off",))
        widget.config(state="disabled")

    @staticmethod
    def _insert_actions(widget, active, groups):
        widget.insert("end", "ACTIONS\n", ("life_group",))
        for title, rows in groups:
            widget.insert("end", f"{title}\n", ("life_subgroup",))
            for start in range(0, len(rows), 2):
                pair = rows[start:start + 2]
                for column, (key, label, signal) in enumerate(pair):
                    chip = f"[{key}] {label}"
                    cell = chip.ljust(ACTION_COLUMN_WIDTH)
                    widget.insert(
                        "end", cell,
                        ("life_action_on" if signal in active
                         else "life_action_off",))
                    if column == 0 and len(pair) == 2:
                        widget.insert("end", "| ", ("life_text",))
                widget.insert("end", "\n", ("life_text",))
        widget.insert("end", "\n", ("life_text",))


class LifePage:
    """Dedicated notebook page: scoopers, reservoir, and carousel."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=12)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=1)

        header = ttk.Frame(self.frame)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Life Detection").grid(
            row=0, column=0, sticky="w")
        self._status = ttk.Label(header, text=STATUS_WAITING)
        self._status.grid(row=0, column=1, sticky="e")

        body = ttk.Frame(self.frame)
        body.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        for column in range(3):
            body.columnconfigure(column, weight=1, uniform="life")
        body.rowconfigure(0, weight=1)

        left_frame = ttk.LabelFrame(
            body, text="Scoopers / Auger", padding=6)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_frame.columnconfigure(0, weight=1)
        left_frame.rowconfigure(0, weight=1)
        middle_frame = ttk.LabelFrame(
            body, text="Reservoir / Pumps", padding=6)
        middle_frame.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        middle_frame.columnconfigure(0, weight=1)
        middle_frame.rowconfigure(0, weight=1)
        right_frame = ttk.LabelFrame(
            body, text="Carousel / Environment", padding=6)
        right_frame.grid(row=0, column=2, sticky="nsew")
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(0, weight=1)

        self.left_panel = LifePanel(
            self._text_panel(left_frame), section="left")
        self.middle_panel = LifePanel(
            self._text_panel(middle_frame), section="middle")
        self.right_panel = LifePanel(
            self._text_panel(right_frame), section="right")

    @staticmethod
    def _text_panel(parent):
        text = tk.Text(parent, height=28, width=24, wrap="word",
                       state="disabled", font=_life_text_font())
        scroll = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        for sequence, units in (("<Button-4>", -2), ("<Button-5>", 2)):
            text.bind(sequence,
                      lambda _event, u=units: _scroll_text(text, u))
        text.bind(
            "<MouseWheel>",
            lambda event: _scroll_text(
                text, -2 if event.delta > 0 else 2))
        return text

    def update(self, snap: dict):
        telemetry = snap.get("telemetry", {})
        self.left_panel.draw(telemetry, snap)
        self.middle_panel.draw(telemetry, snap)
        self.right_panel.draw(telemetry, snap)
        self._status.config(text=life_status_text(telemetry))

    def clear(self):
        self.left_panel.draw({}, {})
        self.middle_panel.draw({}, {})
        self.right_panel.draw({}, {})
        self._status.config(text=STATUS_WAITING)

    def refresh(self):
        """No-op hook; text panels are kept current while hidden."""
        pass


def _life_text_font():
    """Monospaced font for the Life tables so the columns line up."""
    font = tkfont.nametofont("TkFixedFont").copy()
    size = int(font.actual("size"))
    # Positive sizes are points; negative sizes are pixels.  One step below
    # the default keeps a full action row inside a three-column page.
    font.configure(size=size - 2 if size > 0 else size + 2)
    return font


def _scroll_text(widget, units):
    widget.yview_scroll(units, "units")
    return "break"


def configure_life_tags(widget):
    """Configure the Text tags used by the Life Detection panels."""
    widget.tag_configure("life_group", foreground="#1c71d8",
                         underline=True)
    widget.tag_configure("life_subgroup", foreground="#5c6b7a")
    widget.tag_configure("life_text", foreground="#333333")
    widget.tag_configure("life_off", foreground="#888888")
    widget.tag_configure(
        "life_action_on", foreground="#000000", background="#b7f7c1")
    widget.tag_configure(
        "life_action_off", foreground="#000000", background="#ffc7c7")
    widget.tag_configure("life_on", foreground="#0b6b3a")
    widget.tag_configure(
        "life_error", foreground="#ffffff", background="#b91c1c")
    widget.tag_configure(
        "life_live", foreground="#ffffff", background="#1a7f37")
    widget.tag_configure(
        "life_missing", foreground="#ffffff", background="#b91c1c")


def last_life_packet_line(telemetry):
    received_at = telemetry.get("_received_at")
    if not isinstance(received_at, (int, float)):
        return "Last: --:--:--   |  --s ago"
    age = max(0.0, time.time() - received_at)
    stamp = time.strftime("%H:%M:%S", time.localtime(received_at))
    return f"Last: {stamp}   |  {int(age):02d}s ago"

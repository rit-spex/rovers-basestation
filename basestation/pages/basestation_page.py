# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : basestation_page.py
# purpose       : Basestation notebook page: panels and module area
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Basestation page layout.

This page owns the simulation banner, Inputs panel, and module panel
area.  The sidebar is a panel of its own (``panels/status.py``); the
display routes telemetry to each panel.
"""

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None
    ttk = None

from basestation.panels.arm import ArmPanel
from basestation.panels.autonomous import AutonomousPanel
from basestation.panels.inputs import InputsPanel
from basestation.panels.status import StatusPanel
from basestation.pages.life_page import LIFE_PANEL_CLASSES

MODULE_PANEL_CLASSES = (ArmPanel, AutonomousPanel) + LIFE_PANEL_CLASSES
DEFAULT_LIFE_PANEL = "scooper"

MODULE_LABELS = {"nothing": "None", "arm": "Arm",
                 "life": "Life Detection", "auto": "Autonomous"}


class BasestationPage:
    """The main Basestation tab: status sidebar plus telemetry panels."""

    def __init__(self, parent, display):
        self.display = display
        self.frame = ttk.Frame(parent)
        self._build(display)

    def _build(self, display):
        main = ttk.Frame(self.frame, padding=8)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        if display.simulation:
            self._build_sim_banner(main, display)

        content = ttk.Frame(main)
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)
        display.status_panel = StatusPanel(content)
        self._build_panels(content, display)

    @staticmethod
    def _build_sim_banner(parent, display):
        banner = tk.Frame(parent, background="#d22")
        banner.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        banner.columnconfigure(0, weight=1)
        tk.Label(banner, text="SIMULATION MODE", background="#d22",
                 foreground="white", font=("Arial", 16, "bold"), pady=12,
                 ).grid(row=0, column=0, sticky="w", padx=16)
        display._view_var = tk.StringVar(value=MODULE_LABELS["nothing"])
        display._view_dropdown = ttk.Combobox(
            banner, textvariable=display._view_var,
            values=list(MODULE_LABELS.values()),
            state="readonly", width=18)
        display._view_dropdown.grid(row=0, column=1, padx=12)
        display._view_dropdown.bind(
            "<<ComboboxSelected>>", display._on_view_selected)

    def _build_panels(self, parent, display):
        panels = ttk.Frame(parent)
        panels.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        panels.columnconfigure(0, weight=1, uniform="main")
        panels.columnconfigure(1, weight=1, uniform="main")
        panels.rowconfigure(0, weight=1)

        display.inputs_panel = InputsPanel(panels)
        display.inputs_panel.frame.grid(
            row=0, column=0, sticky="nsew", padx=(0, 8))

        module_area = ttk.Frame(panels)
        module_area.grid(row=0, column=1, sticky="nsew")
        module_area.columnconfigure(0, weight=1)
        module_area.rowconfigure(0, weight=1)

        display._module_panels = {}
        for panel_class in MODULE_PANEL_CLASSES:
            panel = panel_class(module_area)
            display._module_panels[panel.key] = panel
        display._module_placeholder = ttk.Label(
            module_area, text="Waiting for rover telemetry...",
            anchor="center")
        display._module_placeholder.grid(row=0, column=0, sticky="nsew")

        display._life_panel_key = DEFAULT_LIFE_PANEL
        display._visible_module_panel = "unset"

        # Compatibility aliases for tests and older call sites.
        display.devices_text = display.inputs_panel.text
        display.arm_text = display._module_panels["arm"].text
        display.arm_panel = display._module_panels["arm"]
        display.auto_text = display._module_panels["auto"].text
        display._show_main_module_panel()

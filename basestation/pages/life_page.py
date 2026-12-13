# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_page.py
# purpose       : Life Detection notebook page built from the common panels
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Detection page composed from the same panels as the main view."""

try:
    from tkinter import ttk
except ImportError:
    ttk = None

from basestation.panels.life_carousel import LifeCarouselPanel
from basestation.panels.life_base import STATUS_WAITING, life_status_text
from basestation.panels.life_reservoir import LifeReservoirPanel
from basestation.panels.life_scooper import LifeScooperPanel

# Shift+PageUp/PageDown cycles the Life module panel in this order.
LIFE_PANEL_CLASSES = (
    LifeScooperPanel,
    LifeCarouselPanel,
    LifeReservoirPanel,
)


class LifeDetectionPage:
    """Three-column Life Detection page using the shared panel modules."""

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

        self.scooper = LifeScooperPanel(body)
        self.scooper.frame.grid(row=0, column=0, sticky="nsew",
                               padx=(0, 6))
        self.reservoir = LifeReservoirPanel(body)
        self.reservoir.frame.grid(row=0, column=1, sticky="nsew",
                                  padx=(0, 6))

        self.carousel = LifeCarouselPanel(body)
        self.carousel.frame.grid(row=0, column=2, sticky="nsew")

        self.panels = (
            self.scooper, self.reservoir, self.carousel,
        )

    def update(self, snap: dict):
        telemetry = snap.get("telemetry", {})
        for panel in self.panels:
            panel.update(telemetry, snap)
        self._status.config(text=life_status_text(telemetry))

    def clear(self):
        for panel in self.panels:
            panel.reset()
        self._status.config(text=STATUS_WAITING)

    def refresh(self):
        """Text panels are kept current while the tab is hidden."""
        pass

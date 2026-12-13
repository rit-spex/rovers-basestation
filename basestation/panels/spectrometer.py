# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spectrometer.py
# purpose       : Spectrometer panel: top wavelengths and summary
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Spectrometer panel: top wavelengths and spectrometer summary."""

from basestation.devices.keyboard import HELD, JUST_PRESSED
from basestation.panels.base import (
    TextPanel, editing_text, insert_action_chips, insert_item_table,
    text_table)
from basestation.panels.life_base import spec_result_label
from basestation.panels.life_render import configure_life_tags
from basestation.panels.spectrum_data import (
    COUNT_SIGNALS, TOP_PEAKS, local_maxima, spectrum_from_telemetry)
from basestation.panels.telemetry_render import PLACEHOLDER, format_value

ACTION_GROUPS = (
    ("Heater / Spectrometer", (
        ("B", "Heater", "heater_toggle"),
        ("V", "Halogen", "halogen_toggle"),
        ("Z", "Spec Test", "spec_test"),
        ("X", "Spec Dark", "spec_dark"),
        ("C", "Spec Abort", "spec_abort"),
        ("F1", "Profile", "spec_profile_next"),
    )),
)
_STATE_KEYS = (
    "start_nm", "step_nm", "spec_state", "spec_result",
    "spec_peak_nm", "spec_peak_counts", *COUNT_SIGNALS,
)


class SpectrometerPanel(TextPanel):
    key = "spectrometer"
    title = "Spectrometer"
    use_life_font = True

    def __init__(self, parent):
        super().__init__(parent)
        configure_life_tags(self.text)

    def update(self, telemetry, snap, module_view="nothing"):
        key_state = (snap or {}).get("keyboard") or {}
        active = {signal for signal, state in key_state.items()
                  if state in (JUST_PRESSED, HELD)}
        state_key = (
            tuple(telemetry.get(key) for key in _STATE_KEYS),
            tuple(sorted(active)),
        )
        if not self.should_redraw(state_key):
            return
        with editing_text(self.text) as widget:
            insert_action_chips(widget, active, ACTION_GROUPS)
            self._insert_top_peaks(widget, telemetry)
            self._insert_summary(widget, telemetry)

    @staticmethod
    def _insert_top_peaks(widget, telemetry):
        widget.insert("end", "TOP 3 WAVELENGTHS\n", ("life_group",))
        bundle = spectrum_from_telemetry(telemetry)
        rows = []
        if bundle is not None:
            wavelengths, counts = bundle
            peaks = local_maxima(counts)
            rows = [
                (f"#{rank}",
                 f"{wavelengths[index]:.1f} nm ({counts[index]:.0f})")
                for rank, index in enumerate(peaks, start=1)
            ]
        row_count = len(rows)
        rows.extend((f"#{rank}", PLACEHOLDER)
                    for rank in range(row_count + 1, TOP_PEAKS + 1))
        for line in text_table(("#", "WAVELENGTH"), rows,
                               indent="", min_width=4,
                               compact_first=True):
            widget.insert("end", line + "\n", ("life_text",))
        widget.insert("end", "\n", ("life_text",))

    @staticmethod
    def _insert_summary(widget, telemetry):
        widget.insert("end", "SPECTROMETER\n", ("life_group",))
        rows = (
            ("State", format_value(telemetry, "spec_state", 0), ""),
            ("Peak", format_value(telemetry, "spec_peak_nm", 0), "nm"),
            ("Peak counts", format_value(
                telemetry, "spec_peak_counts", 0), ""),
        )
        insert_item_table(widget, rows)
        widget.insert("end", "Result: ", ("life_text",))
        result = (PLACEHOLDER if telemetry.get("spec_result") is None
                  else spec_result_label(telemetry))
        widget.insert("end", result + "\n", ("life_text",))

    def reset(self):
        self._last_state = None
        with editing_text(self.text) as widget:
            insert_action_chips(widget, set(), ACTION_GROUPS)
            self._insert_top_peaks(widget, {})
            self._insert_summary(widget, {})

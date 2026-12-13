"""Spectrometer page helpers and protocol round-trip."""

from types import SimpleNamespace

from basestation.gui import Display
from basestation.panels.spectrometer import SpectrometerPanel
from basestation.panels.spectrum_data import (COUNT_SIGNALS, local_maxima,
                                              nice_ticks,
                                              spectrum_from_telemetry,
                                              wavelength_to_color)
from basestation.devices.keyboard import ARM_JOG_KEYS, TK_ARM_JOG_KEYS
from basestation.protocol import CONSTANTS, MessageEncoder


def _telemetry(start_nm, step_nm, counts):
    data = {"start_nm": start_nm, "step_nm": step_nm}
    data.update(dict(zip(COUNT_SIGNALS, counts)))
    return data


class FakeText:
    def __init__(self):
        self.content = ""
        self.tags = {}

    def tag_configure(self, name, **kwargs):
        self.tags[name] = kwargs

    def config(self, **_kwargs):
        pass

    def delete(self, _start, _end):
        self.content = ""

    def insert(self, _index, text, tags=None):
        self.content += text

    def index(self, _index):
        return "1.0"

    def yview(self, *_args):
        return (0.0, 1.0)

    def yview_moveto(self, _fraction):
        pass


def test_spectrometer_panel_contains_top_three_peaks():
    counts = [0] * 64
    counts[10] = 80
    counts[30] = 120
    counts[50] = 60
    telemetry = _telemetry(400, 5, counts)
    telemetry.update({
        "spec_state": 2,
        "spec_result": 1,
        "spec_peak_nm": 550,
        "spec_peak_counts": 120,
    })
    widget = FakeText()
    panel = object.__new__(SpectrometerPanel)
    panel.text = widget
    panel._last_state = None
    panel.update(telemetry, {})

    assert "TOP 3 WAVELENGTHS" in widget.content
    assert "550.0" in widget.content
    assert "120" in widget.content
    assert "SPECTROMETER" in widget.content
    assert "Nile Red: lipid detected" in widget.content


def test_spectrum_requires_complete_wavelength_metadata():
    assert spectrum_from_telemetry({}) is None
    assert spectrum_from_telemetry({"counts_0": 1}) is None
    assert spectrum_from_telemetry(_telemetry(400, 0, [1] * 64)) is None


def test_spectrometer_panel_renders_dash_structure_without_telemetry():
    widget = FakeText()
    panel = object.__new__(SpectrometerPanel)
    panel.text = widget
    panel._last_state = None
    panel.reset()

    assert "TOP 3 WAVELENGTHS" in widget.content
    assert "|#1|         - |" in widget.content
    assert "| State       |     - |       |" in widget.content
    assert "Result: -" in widget.content
    assert "Waiting" not in widget.content


def test_spectrum_builds_the_wavelength_axis():
    counts = [0] * 64
    counts[2] = 40
    wavelengths, values = spectrum_from_telemetry(_telemetry(400, 2, counts))
    assert len(wavelengths) == len(COUNT_SIGNALS) == 64
    assert wavelengths[0] == 400
    assert wavelengths[2] == 404
    assert values[2] == 40


def test_local_maxima_rank_peaks_not_absolute_values():
    # A rising background sits above the first peak, but that peak is
    # still a local maximum and must rank among the top three.
    counts = [5, 9, 5, 20, 30, 40, 30, 20, 10, 3]
    counts[1] = 9
    assert local_maxima(counts) == [5, 1]
    # Local maxima are ranked by their own height, highest first.
    counts = [1, 8, 1, 5, 1, 9, 1]
    assert local_maxima(counts) == [5, 1, 3]


def test_local_maxima_ignores_dark_and_flat_sweeps():
    assert local_maxima([0] * 64) == []
    assert local_maxima([7] * 64) == []
    assert local_maxima([]) == []


def test_nice_ticks_cover_the_axis_with_round_steps():
    ticks = nice_ticks(0, 255, 5)
    assert ticks == [0, 50, 100, 150, 200, 250]


def test_wavelength_fill_colors_follow_the_visible_spectrum():
    blue = wavelength_to_color(470)
    green = wavelength_to_color(530)
    red = wavelength_to_color(680)
    assert blue.startswith("#") and len(blue) == 7
    assert int(blue[5:7], 16) > int(blue[1:3], 16)
    assert int(green[3:5], 16) > int(green[1:3], 16)
    assert int(red[1:3], 16) > int(red[5:7], 16)
    assert wavelength_to_color(300) == wavelength_to_color(900)


def test_page_keys_are_reserved_for_page_navigation():
    assert "KEY_PAGEUP" not in ARM_JOG_KEYS
    assert "KEY_PAGEDOWN" not in ARM_JOG_KEYS
    assert "prior" not in TK_ARM_JOG_KEYS
    assert "next" not in TK_ARM_JOG_KEYS


def test_spectrum_protocol_roundtrip():
    encoder = MessageEncoder()
    payload = {"start_nm": 350, "step_nm": 8,
               "counts_0": 7, "counts_31": 128, "counts_63": 255}
    encoded = encoder.encode_data(
        payload, CONSTANTS.COMPACT_MESSAGES.SPECTRUM_ID)
    decoded, message_id = encoder.decode_data(encoded)

    assert encoder.get_message_name(message_id) == "spectrum"
    assert encoder.is_from_rover(message_id)
    assert decoded["start_nm"] == 350
    assert decoded["step_nm"] == 8
    assert decoded["counts_0"] == 7
    assert decoded["counts_31"] == 128
    assert decoded["counts_63"] == 255


class FakeNotebook:
    def __init__(self, tabs, selected=0):
        self._tabs = tabs
        self._selected = selected

    def tabs(self):
        return self._tabs

    def select(self, tab=None):
        if tab is None:
            return self._tabs[self._selected]
        self._selected = self._tabs.index(tab)
        return tab

    def index(self, tab):
        return self._tabs.index(tab)


def test_page_up_and_down_cycle_with_wraparound():
    notebook = FakeNotebook(("basestation", "spectrometer", "sim"))
    display = SimpleNamespace(notebook=notebook)

    assert Display._switch_page(display, 1) == "break"
    assert notebook.select() == "spectrometer"
    assert Display._switch_page(display, 1) == "break"
    assert notebook.select() == "sim"
    assert Display._switch_page(display, 1) == "break"
    assert notebook.select() == "basestation"
    assert Display._switch_page(display, -1) == "break"
    assert notebook.select() == "sim"

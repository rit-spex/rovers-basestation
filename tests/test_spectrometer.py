"""Spectrometer page helpers and protocol round-trip."""

from types import SimpleNamespace

from basestation.gui import Display
from basestation.gui_spectrometer import (COUNT_SIGNALS, local_maxima,
                                           nice_ticks, spectrum_from_telemetry)
from basestation.keyboard import ARM_JOG_KEYS, TK_ARM_JOG_KEYS
from basestation.protocol import CONSTANTS, MessageEncoder


def _telemetry(start_nm, step_nm, counts):
    data = {"start_nm": start_nm, "step_nm": step_nm}
    data.update(dict(zip(COUNT_SIGNALS, counts)))
    return data


def test_spectrum_requires_complete_wavelength_metadata():
    assert spectrum_from_telemetry({}) is None
    assert spectrum_from_telemetry({"counts_0": 1}) is None
    assert spectrum_from_telemetry(_telemetry(400, 0, [1] * 64)) is None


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

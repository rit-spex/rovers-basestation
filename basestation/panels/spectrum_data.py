# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spectrum_data.py
# purpose       : pure spectrum parsing, peak finding, and axis ticks
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Pure helpers shared by the Spectrometer panel and plot."""

import math

from basestation.protocol import CONSTANTS

TOP_PEAKS = 3
OUT_OF_RANGE_FILL = "#202832"

_SIGNALS = CONSTANTS.PROTOCOL_DEFINITION["messages"]["spectrum"]["signals"]
COUNT_SIGNALS = tuple(sorted(
    (name for name in _SIGNALS if name.startswith("counts_")),
    key=lambda name: int(name.rsplit("_", 1)[1])))


def spectrum_from_telemetry(telemetry: dict):
    """Return ``(wavelengths, counts)`` from a telemetry snapshot.

    ``None`` means the rover has not sent a complete spectrum yet.  The
    protocol defaults every field to zero, so presence of the metadata and
    count signals is what distinguishes "no sweep" from a dark sweep.
    """
    if not telemetry:
        return None
    start = telemetry.get("start_nm")
    step = telemetry.get("step_nm")
    if start is None or step is None:
        return None
    try:
        start = float(start)
        step = float(step)
        counts = [float(telemetry[name]) for name in COUNT_SIGNALS]
    except (KeyError, TypeError, ValueError):
        return None
    if step <= 0:
        return None
    wavelengths = [start + index * step for index in range(len(counts))]
    return wavelengths, counts


def local_maxima(counts, limit: int = TOP_PEAKS) -> list[int]:
    """Indices of the tallest interior local maxima, highest first.

    A peak must be strictly taller than its left neighbour and at least as
    tall as its right neighbour, so a flat top is reported once.  Zero is
    treated as empty rather than a peak, which keeps an all-dark sweep from
    producing a readout.
    """
    peaks = []
    for index in range(1, max(1, len(counts) - 1)):
        value = counts[index]
        if value <= 0:
            continue
        if value > counts[index - 1] and value >= counts[index + 1]:
            peaks.append(index)
    peaks.sort(key=lambda index: (-counts[index], index))
    return peaks[:limit]


def nice_ticks(low: float, high: float, count: int = 6) -> list[float]:
    """Round axis ticks to 1/2/5 times a power of ten."""
    if not math.isfinite(low) or not math.isfinite(high):
        return []
    if high <= low:
        return [low]
    span = high - low
    raw_step = span / max(1, count)
    magnitude = 10.0 ** math.floor(math.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1.5:
        step = magnitude
    elif residual <= 3.5:
        step = 2.0 * magnitude
    elif residual <= 7.5:
        step = 5.0 * magnitude
    else:
        step = 10.0 * magnitude

    tick = math.ceil(low / step) * step
    ticks = []
    while tick <= high + step * 1e-9:
        ticks.append(round(tick, 10))
        tick += step
    return ticks


def wavelength_to_color(wavelength_nm: float, brightness: float = 0.65) -> str:
    """Approximate visible-spectrum RGB for a wavelength.

    The plot fills the area under the curve per wavelength segment, so the
    sweep reads as a spectrum instead of one flat block of color.  Values
    outside 380-780 nm use a dim neutral fill.
    """
    try:
        wavelength = float(wavelength_nm)
    except (TypeError, ValueError):
        return OUT_OF_RANGE_FILL
    if wavelength < 380 or wavelength > 780:
        return OUT_OF_RANGE_FILL

    if wavelength < 440:
        red = -(wavelength - 440) / 60
        green = 0.0
        blue = 1.0
    elif wavelength < 490:
        red = 0.0
        green = (wavelength - 440) / 50
        blue = 1.0
    elif wavelength < 510:
        red = 0.0
        green = 1.0
        blue = -(wavelength - 510) / 20
    elif wavelength < 580:
        red = (wavelength - 510) / 70
        green = 1.0
        blue = 0.0
    elif wavelength < 645:
        red = 1.0
        green = -(wavelength - 645) / 65
        blue = 0.0
    else:
        red = 1.0
        green = 0.0
        blue = 0.0

    def channel(value):
        return max(0, min(255, round(255 * (value * brightness) ** 0.8)))

    return f"#{channel(red):02x}{channel(green):02x}{channel(blue):02x}"

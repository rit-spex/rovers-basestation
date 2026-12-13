# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : sensors.py
# purpose       : Sensors panel: GPS and 9-DOF IMU readouts
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""GPS and 9-DOF IMU panel for the Telemetry page.

Expected telemetry keys (the rover side must publish these):
  gps_latitude, gps_longitude, gps_altitude, gps_speed, gps_fix,
  gps_satellites
  imu_roll, imu_pitch, imu_yaw
  imu_accel_x/y/z, imu_gyro_x/y/z, imu_mag_x/y/z
"""

from basestation.panels.base import (
    TextPanel, editing_text, text_table)
from basestation.panels.telemetry_render import (
    configure_telemetry_tags, format_value)

GPS_FIELDS = (
    ("Latitude", "gps_latitude", "deg", 6),
    ("Longitude", "gps_longitude", "deg", 6),
    ("Altitude", "gps_altitude", "m", 1),
    ("Speed", "gps_speed", "m/s", 2),
    ("Fix", "gps_fix", "", None),
    ("Satellites", "gps_satellites", "", 0),
)
IMU_ORIENTATION = (
    ("Roll", "imu_roll"),
    ("Pitch", "imu_pitch"),
    ("Yaw", "imu_yaw"),
)
IMU_VECTORS = (
    ("Accel", "imu_accel", "m/s2", 2),
    ("Gyro", "imu_gyro", "deg/s", 2),
    ("Mag", "imu_mag", "uT", 1),
)
SENSOR_TELEMETRY_KEYS = frozenset((
    *(key for _label, key, _units, _decimals in GPS_FIELDS),
    *(key for _label, key in IMU_ORIENTATION),
    *(f"{prefix}_{axis}" for _label, prefix, _units, _decimals
      in IMU_VECTORS for axis in ("x", "y", "z")),
))
_STATE_KEYS = tuple(sorted(SENSOR_TELEMETRY_KEYS))


def sensors_ready(telemetry: dict) -> bool:
    """True once the rover has sent at least one sensor field."""
    return any(key in telemetry for key in SENSOR_TELEMETRY_KEYS)


def render_sensors(widget, telemetry):
    """Insert the full GPS and IMU readout; missing values show a dash."""
    widget.insert("end", "GPS\n", ("telemetry_group",))
    gps_rows = [
        (label, format_value(telemetry, key, decimals), units)
        for label, key, units, decimals in GPS_FIELDS
    ]
    for line in text_table(("ITEM", "VALUE", "UNITS"), gps_rows):
        widget.insert("end", line + "\n", ("telemetry_text",))

    widget.insert("end", "\n9-DOF IMU\n", ("telemetry_group",))
    orientation = tuple(
        format_value(telemetry, key, 1)
        for _label, key in IMU_ORIENTATION
    )
    for line in text_table(("ORIENTATION", "ROLL", "PITCH", "YAW"),
                           (("deg", *orientation),)):
        widget.insert("end", line + "\n", ("telemetry_text",))

    widget.insert("end", "\n", ("telemetry_text",))
    vector_rows = [
        (f"{label} ({units})",
         format_value(telemetry, f"{prefix}_x", decimals),
         format_value(telemetry, f"{prefix}_y", decimals),
         format_value(telemetry, f"{prefix}_z", decimals))
        for label, prefix, units, decimals in IMU_VECTORS
    ]
    for line in text_table(("AXIS", "X", "Y", "Z"), vector_rows):
        widget.insert("end", line + "\n", ("telemetry_text",))


class SensorsPanel(TextPanel):
    """GPS fix and 9-DOF IMU orientation/accel/gyro/mag readout."""

    key = "sensors"
    title = "Sensors"
    use_life_font = True

    def __init__(self, parent):
        super().__init__(parent)
        configure_telemetry_tags(self.text)
        self.reset()

    def render(self, widget, telemetry):
        render_sensors(widget, telemetry)

    def update(self, telemetry, snap, module_view="nothing"):
        state_key = tuple(telemetry.get(key) for key in _STATE_KEYS)
        if not self.should_redraw(state_key):
            return
        with editing_text(self.text) as widget:
            self.render(widget, telemetry)

    def reset(self):
        """Redraw the empty layout with dash placeholders."""
        self._last_state = None
        with editing_text(self.text) as widget:
            self.render(widget, {})

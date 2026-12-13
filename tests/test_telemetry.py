"""BMS and Sensors panel formatting for the Telemetry page."""

from basestation.panels.autonomous import autonomous_rows
from basestation.panels.bms import BMSPanel, bms_ready
from basestation.panels.sensors import SensorsPanel, sensors_ready


class FakeText:
    def __init__(self):
        self.content = ""
        self.inserts = []
        self.tags = {}

    def tag_configure(self, name, **kwargs):
        self.tags[name] = kwargs

    def insert(self, _index, text, tags=None):
        self.content += text
        self.inserts.append((text, tuple(tags or ())))


def _render(panel_class, telemetry):
    widget = FakeText()
    panel = object.__new__(panel_class)
    panel.render(widget, telemetry)
    return widget


def _bold(widget):
    return "".join(text for text, tags in widget.inserts
                   if "telemetry_bold" in tags)


def test_bms_panel_shows_pack_cells_and_currents():
    telemetry = {
        "battery_voltage": 24.6,
        "battery_percent": 87.54,
        "cell_1_voltage": 4.1,
        "cell_1_percent": 88.2,
        "cell_2_voltage": 4.05,
        "cell_2_percent": 87.0,
        "current_36v_1": 1.234,
        "current_24v_4": 2.0,
        "current_12v_1": 0.5,
        "current_5v_2": 1.0,
    }

    widget = _render(BMSPanel, telemetry)

    assert bms_ready(telemetry)
    assert "BATTERY" in widget.content
    assert "Battery voltage: 24.60 V" in widget.content
    assert "87.5%" in widget.content
    assert "| CELL | VOLTAGE |" in widget.content
    assert "|    1 |   4.100 |  88.2 |" in widget.content
    assert "36V |  1.23 |" in widget.content
    assert "24V |     - |     - |     - |  2.00 |" in widget.content
    assert "12V |  0.50 |     - |" in widget.content
    assert "  5V  |     - |  1.00 |" in widget.content
    # The stack and cell percentages are tagged bold.
    assert "87.5%" in _bold(widget)
    assert "88.2" in _bold(widget)


def test_bms_panel_renders_full_layout_without_telemetry():
    widget = _render(BMSPanel, {})

    assert not bms_ready({})
    assert "BATTERY" in widget.content
    assert "Battery voltage: - V" in widget.content
    assert "Stack: -%" in widget.content
    assert "CELLS" in widget.content
    assert "CURRENT SENSE (A)" in widget.content
    assert "36V |     - |     - |     - |     - |" in widget.content
    assert "Waiting" not in widget.content


def test_sensors_panel_shows_gps_and_nine_dof_imu():
    telemetry = {
        "gps_latitude": 43.0841,
        "gps_longitude": -77.67,
        "gps_altitude": 168.2,
        "gps_speed": 0.0,
        "gps_fix": 3,
        "gps_satellites": 9,
        "imu_roll": 1.2,
        "imu_pitch": -0.4,
        "imu_yaw": 179.9,
        "imu_accel_x": 0.01,
        "imu_accel_y": -0.02,
        "imu_accel_z": 0.98,
        "imu_gyro_x": 1.5,
        "imu_gyro_y": -2.5,
        "imu_gyro_z": 0.5,
        "imu_mag_x": 21.0,
        "imu_mag_y": -4.0,
        "imu_mag_z": 44.5,
    }

    widget = _render(SensorsPanel, telemetry)

    assert sensors_ready(telemetry)
    assert "GPS" in widget.content
    assert "43.084100" in widget.content
    assert "-77.670000" in widget.content
    assert "168.2" in widget.content
    assert "9-DOF IMU" in widget.content
    assert "ORIENTATION" in widget.content
    assert "179.9" in widget.content
    assert "Accel (m/s2)" in widget.content
    assert "Gyro (deg/s)" in widget.content
    assert "Mag (uT)" in widget.content
    assert "21.0" in widget.content


def test_sensors_panel_renders_full_layout_without_telemetry():
    widget = _render(SensorsPanel, {})

    assert not sensors_ready({})
    assert "GPS" in widget.content
    assert "9-DOF IMU" in widget.content
    assert "ORIENTATION" in widget.content
    assert "Accel (m/s2)" in widget.content
    assert "Waiting" not in widget.content


def test_autonomous_rows_keep_structure_with_dash_placeholders():
    rows = dict(autonomous_rows({}))

    assert rows == {
        "Drive Speed Left": "-",
        "Drive Speed Right": "-",
        "Yaw": "-",
        "Pitch": "-",
        "Roll": "-",
    }

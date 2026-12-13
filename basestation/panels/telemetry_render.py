"""Text tag palette shared by the Telemetry-page panels."""

from basestation.panels.base import life_text_font


PLACEHOLDER = "-"


def format_value(telemetry, key, decimals=2):
    """Format a telemetry value, showing a dash when it is absent."""
    value = telemetry.get(key)
    if value is None:
        return PLACEHOLDER
    if isinstance(value, bool):
        return "YES" if value else "NO"
    if decimals is None:
        return str(value)
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return str(value)


def configure_telemetry_tags(widget):
    """Configure the tags used by the BMS and Sensors panels."""
    bold = life_text_font(widget)
    bold.configure(weight="bold")
    widget.tag_configure("telemetry_group", foreground="#1c71d8",
                         underline=True)
    widget.tag_configure("telemetry_text", foreground="#333333")
    widget.tag_configure("telemetry_off", foreground="#888888")
    widget.tag_configure("telemetry_bold", foreground="#000000", font=bold)

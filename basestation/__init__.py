"""RIT SPEX rover basestation."""

try:
    import inputs as _inputs
except Exception:  # inputs is optional; gamepads.py handles it too
    _inputs = None


def _repair_inputs_event_map():
    """Make inputs.EVENT_MAP['type_codes'] reusable across device scans."""
    if _inputs is None:
        return
    _inputs.EVENT_MAP = tuple(
        (key, tuple((name, code) for code, name in _inputs.EVENT_TYPES))
        if key == "type_codes" else (key, value)
        for key, value in _inputs.EVENT_MAP)


_repair_inputs_event_map()

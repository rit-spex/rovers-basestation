# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_render.py
# purpose       : shared Text-widget tag palette for the Life panels
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life panel Text tag palette shared with the Spectrometer panel."""


def configure_life_tags(widget):
    """Configure the Text tags shared by the Life panels."""
    widget.tag_configure("life_group", foreground="#1c71d8",
                         underline=True)
    widget.tag_configure("life_subgroup", foreground="#5c6b7a")
    widget.tag_configure("life_text", foreground="#333333")
    widget.tag_configure("life_off", foreground="#888888")
    widget.tag_configure(
        "life_action_on", foreground="#000000", background="#b7f7c1")
    widget.tag_configure(
        "life_action_off", foreground="#000000", background="#ffc7c7")
    widget.tag_configure("life_on", foreground="#0b6b3a")
    widget.tag_configure(
        "life_error", foreground="#ffffff", background="#b91c1c")
    widget.tag_configure(
        "life_live", foreground="#ffffff", background="#1a7f37")
    widget.tag_configure(
        "life_missing", foreground="#ffffff", background="#b91c1c")

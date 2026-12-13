# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : base.py
# purpose       : shared text-panel helpers used by every panel
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Common building blocks for the selectable Basestation panels.

Panels own their own telemetry formatting; this module holds the
generic Text widget lifecycle, scrolling, fonts, action chips, and
bordered-table helpers they all share.
"""

from contextlib import contextmanager

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk
except ImportError:
    tk = None
    tkfont = None
    ttk = None

ACTION_COLUMN_WIDTH = 15


def smaller_font(widget):
    """Default font, one point smaller."""
    font = tkfont.Font(root=widget, font=widget.cget("font"))
    return (font.actual("family"), font.actual("size") - 1,
            font.actual("weight"))


def life_text_font(_widget=None):
    """Monospaced font so the column tables line up."""
    font = tkfont.nametofont("TkFixedFont").copy()
    size = int(font.actual("size"))
    # Positive sizes are points; negative sizes are pixels.  One step below
    # the default keeps a full action row inside a narrow panel.
    font.configure(size=size - 2 if size > 0 else size + 2)
    return font


def text_table(headers, rows, indent="  ", min_width=4,
               compact_first=False) -> list[str]:
    """Bordered text table in the SpaceMouse readout style.

    ``headers`` is the header row and ``rows`` are (label, *values).
    Labels are left-aligned; headers and values are right-aligned in
    columns at least ``min_width`` characters wide.  ``compact_first``
    removes the padding around the first column so short row labels such
    as the pose table's A/T/R sit tight against the border.
    """
    label_width = max(
        min_width, len(str(headers[0])),
        *(len(str(row[0])) for row in rows))
    data_width = max(
        min_width,
        *(len(str(cell)) for row in rows for cell in row[1:]),
        *(len(str(header)) for header in headers[1:]),
    )

    def line(cells) -> str:
        values = [f"{str(cell):>{data_width}}" for cell in cells[1:]]
        if compact_first:
            return f"{indent}|{cells[0]}|" + " | ".join(values) + " |"
        body = " | ".join(
            [f"{str(cells[0]):<{label_width}}"] + values)
        return f"{indent}| {body} |"

    rendered = [line(headers)]
    rendered.extend(line(row) for row in rows)
    return rendered


def text_panel(parent, title, font_factory=None):
    """Build one titled panel holding a scrollable read-only Text widget."""
    frame = ttk.LabelFrame(parent, text=title, padding=6)
    frame.grid(row=0, column=0, sticky="nsew")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    text = tk.Text(frame, height=24, width=40, wrap="word",
                   state="disabled")
    if font_factory is not None:
        text.configure(font=font_factory(text))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    text.grid(row=0, column=0, sticky="nsew")
    scroll.grid(row=0, column=1, sticky="ns")
    for sequence, units in (("<Button-4>", -2), ("<Button-5>", 2)):
        text.bind(sequence,
                  lambda _event, u=units: scroll_text(text, u))
    text.bind(
        "<MouseWheel>",
        lambda event: scroll_text(
            text, -2 if event.delta > 0 else 2))
    return frame, text


def scroll_text(widget, units):
    """Gentler wheel scrolling for the read-only panel text."""
    widget.yview_scroll(units, "units")
    return "break"


@contextmanager
def editing_text(widget):
    """Clear a read-only Text widget, then restore its state and scroll."""
    top = widget.index("@0,0")
    stick = widget.yview()[1] >= 0.999
    widget.config(state="normal")
    widget.delete("1.0", "end")
    try:
        yield widget
    finally:
        widget.config(state="disabled")
        if stick:
            widget.yview_moveto(1.0)
        else:
            widget.yview(top)


def set_text(widget, content):
    """Rewrite a text widget only when content changed, keeping scroll."""
    if getattr(widget, "_last_content", None) == content:
        return
    widget._last_content = content
    with editing_text(widget) as text:
        text.insert("end", content)


def insert_action_chips(widget, active, groups,
                        column_width=ACTION_COLUMN_WIDTH,
                        group_tag="life_group",
                        subgroup_tag="life_subgroup",
                        text_tag="life_text",
                        on_tag="life_action_on",
                        off_tag="life_action_off"):
    """Insert colored key/label chips for a panel's actions."""
    widget.insert("end", "ACTIONS\n", (group_tag,))
    for title, rows in groups:
        widget.insert("end", f"{title}\n", (subgroup_tag,))
        for start in range(0, len(rows), 2):
            pair = rows[start:start + 2]
            for column, (key, label, signal) in enumerate(pair):
                chip = f"[{key}] {label}"
                cell = chip.ljust(column_width)
                widget.insert(
                    "end", cell,
                    (on_tag if signal in active else off_tag,))
                if column == 0 and len(pair) == 2:
                    widget.insert("end", "| ", (text_tag,))
            widget.insert("end", "\n", (text_tag,))
    widget.insert("end", "\n", (text_tag,))


def insert_item_table(widget, rows, headers=("ITEM", "VALUE", "UNITS"),
                      tag="life_text", **table_kwargs):
    """Insert one bordered item/value table."""
    for line in text_table(headers, rows, min_width=4, **table_kwargs):
        widget.insert("end", line + "\n", (tag,))


class TextPanel:
    """Common behaviour for panels built around one Text widget."""

    key = ""
    title = ""
    use_life_font = False
    _last_state = None

    def __init__(self, parent):
        font_factory = life_text_font if self.use_life_font else smaller_font
        self.frame, self.text = text_panel(
            parent, self.title, font_factory=font_factory)

    def should_redraw(self, state_key):
        """True when ``state_key`` differs from the last rendered state."""
        if self._last_state == state_key:
            return False
        self._last_state = state_key
        return True

    def update(self, telemetry, snap, module_view="nothing"):
        raise NotImplementedError

    def reset(self):
        pass

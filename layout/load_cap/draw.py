"""Geometry of the load capacitor (both MIM levels) and one crystal-pin connection.

Run through `run_load_cap.py`; needs the `klayout` Python package. All
dimensions are micrometres.
"""

from __future__ import annotations

from pathlib import Path

import klayout.db as db

# --- the stated capacitor -----------------------------------------------------
UNIT_UM = 22.2  # square unit plate; under the PDK generator's 30 um limit
COLS, ROWS = 4, 2
GAP_UM = 1.2  # between unit top plates (capm.2a asks 0.84)
EDGE_UM = 0.5  # bottom plate beyond the outer top plates

# --- assumed gate and clamp sizes (mos_array / diode generator params) -------
NFET = {"w_um": 2.5, "l_um": 0.15, "fingers": 4}  # W = 10 um
PFET = {"w_um": 2.5, "l_um": 0.15, "fingers": 8, "flavor": "pfet"}  # W = 20 um
DIODE_UM = 2.0  # square junction, one to VSS and one to VDD

LAYERS = {
    "nwell": (64, 20), "diff": (65, 20), "tap": (65, 44), "poly": (66, 20),
    "licon1": (66, 44), "li1": (67, 20), "mcon": (67, 44), "met1": (68, 20),
    "via1": (68, 44), "met2": (69, 20), "via2": (69, 44), "met3": (70, 20),
    "via3": (70, 44), "met4": (71, 20), "via4": (71, 44), "met5": (72, 20),
    "capm": (89, 44), "cap2m": (97, 44), "psdm": (94, 20),
}
LABELS = {"li1": (67, 5), "met1": (68, 5), "met3": (70, 5), "met4": (71, 5), "met5": (72, 5)}

# level -> (bottom metal, top plate, top via, top metal)
LEVELS = {
    "m3": ("met3", "capm", "via3", "met4"),
    "m4": ("met4", "cap2m", "via4", "met5"),
}
# top via: size, pitch, strap width (met5 is 1.6 um minimum)
TOP_VIA = {"m3": (0.2, 0.8, 0.5), "m4": (0.8, 1.6, 1.6)}


class Cell:
    def __init__(self, layout: db.Layout, name: str):
        self.layout = layout
        self.cell = layout.create_cell(name)

    def rect(self, layer: str, x0: float, y0: float, x1: float, y1: float) -> None:
        idx = self.layout.layer(*LAYERS[layer])
        self.cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))

    def square(self, layer: str, x: float, y: float, side: float) -> None:
        self.rect(layer, x - side / 2, y - side / 2, x + side / 2, y + side / 2)

    def label(self, layer: str, text: str, x: float, y: float) -> None:
        idx = self.layout.layer(*LABELS[layer])
        self.cell.shapes(idx).insert(db.DText(text, x, y))


def _new_layout() -> db.Layout:
    layout = db.Layout()
    layout.dbu = 0.001
    return layout


def plate_extent() -> tuple[float, float]:
    """Width and height of the continuous bottom plate."""
    return (
        COLS * UNIT_UM + (COLS - 1) * GAP_UM + 2 * EDGE_UM,
        ROWS * UNIT_UM + (ROWS - 1) * GAP_UM + 2 * EDGE_UM,
    )


def capacitor(cell: Cell, level: str) -> dict:
    """Draw the unit array with its bottom plate's lower-left corner at (0, 0).

    Returns the connection points: `top` on the top metal above the array, and
    `bottom` on a bottom-metal tab left of it.
    """
    bottom, plate, via, top = LEVELS[level]
    via_um, pitch, strap = TOP_VIA[level]
    width, height = plate_extent()
    cell.rect(bottom, 0, 0, width, height)
    bar_y = height + 2.0
    for col in range(COLS):
        x0 = EDGE_UM + col * (UNIT_UM + GAP_UM)
        for row in range(ROWS):
            y0 = EDGE_UM + row * (UNIT_UM + GAP_UM)
            cell.rect(plate, x0, y0, x0 + UNIT_UM, y0 + UNIT_UM)
            for frac in (0.2, 0.5, 0.8):
                x = round(x0 + frac * UNIT_UM, 2)
                y = y0 + 1.0
                while y <= y0 + UNIT_UM - 1.0:
                    cell.square(via, x, round(y, 3), via_um)
                    y += pitch
        for frac in (0.2, 0.5, 0.8):
            x = round(x0 + frac * UNIT_UM, 2)
            cell.rect(top, x - strap / 2, EDGE_UM + 0.1, x + strap / 2, bar_y)
    first = round(EDGE_UM + 0.2 * UNIT_UM, 2) - strap / 2
    last = round(EDGE_UM + (COLS - 1) * (UNIT_UM + GAP_UM) + 0.8 * UNIT_UM, 2) + strap / 2
    cell.rect(top, first, bar_y - 1.0, last, bar_y + 1.0)
    # bottom-plate tab
    cell.rect(bottom, -6.0, 2.0, 0.5, 6.0)
    return {"top": (last - 1.0, bar_y), "bottom": (-4.0, 4.0)}


def substrate_tap(cell: Cell, x: float, y: float) -> None:
    """A contacted p+ tap with an li1 pad, its contact's lower-left at (x, y)."""
    cell.rect("licon1", x, y, x + 0.17, y + 0.17)
    cell.rect("tap", x - 0.5, y - 0.5, x + 1.0, y + 1.0)
    cell.rect("psdm", x - 0.625, y - 0.625, x + 1.125, y + 1.125)
    cell.rect("li1", x - 0.5, y - 0.5, x + 1.0, y + 1.0)


def write_capacitor(level: str, path: Path) -> None:
    """The capacitor alone, plates on separate nets CT/CB, plus a VSS tap."""
    layout = _new_layout()
    cell = Cell(layout, f"cap_{level}")
    pts = capacitor(cell, level)
    bottom, _, _, top = LEVELS[level]
    cell.label(top, "CT", *pts["top"])
    cell.label(bottom, "CB", *pts["bottom"])
    substrate_tap(cell, -12.0, 1.0)
    cell.label("li1", "VSS", -11.9, 1.1)
    layout.write(str(path))


# --- the pin connection -------------------------------------------------------

# via stack from li1 upward: (cut, cut side, metal above, pad side)
STACK = [
    ("mcon", 0.17, "met1", 0.40),
    ("via1", 0.15, "met2", 0.40),
    ("via2", 0.20, "met3", 0.70),
    ("via3", 0.20, "met4", 0.70),
]


def via_stack(cell: Cell, x: float, y: float, low: str, high: str) -> None:
    names = ["li1", "met1", "met2", "met3", "met4"]
    if low != "li1":
        cell.square(low, x, y, dict((m, p) for _, _, m, p in STACK)[low])
    for i in range(names.index(low), names.index(high)):
        cut, side, metal, pad = STACK[i]
        cell.square(cut, x, y, side)
        cell.square(metal, x, y, pad)
        if names[i] != "li1":
            cell.square(names[i], x, y, pad)


def _wire(cell: Cell, layer: str, points: list[tuple[float, float]], width: float) -> None:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        h = width / 2
        cell.rect(layer, min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)


def _place(cell: Cell, gds: Path, x: float, y: float) -> None:
    source = db.Layout()
    source.read(str(gds))
    top = source.top_cell()
    child = cell.layout.create_cell(top.name)
    child.copy_tree(top)
    cell.cell.insert(db.DCellInstArray(child.cell_index(), db.DTrans(db.DVector(x, y))))


def write_pin(path: Path, blocks: dict, control: str | None = None) -> None:
    """XIN: capacitor (m3 level) + nfet and pfet gates + clamp diodes.

    `blocks` maps nfet/pfet/dn/dp to (gds path, generator report). `control`
    names a conductor level; the result then has no clamp diodes and a long
    comb of that level on the pin, and every antenna checker must flag it.
    """
    layout = _new_layout()
    cell = Cell(layout, "pin_xin" if control is None else f"pin_control_{control}")
    pts = capacitor(cell, "m3")

    width, height = plate_extent()
    origin = {"nfet": (112.0, 30.0), "pfet": (122.0, 30.0), "dn": (112.0, 15.0), "dp": (122.0, 15.0)}
    port = {}
    for key, (gds, report) in blocks.items():
        if control is not None and key in ("dn", "dp"):
            continue
        x, y = origin[key]
        _place(cell, gds, x, y)
        for p in report["ports"]:
            port[f"{key}.{p['name']}"] = (x + p["x_um"], y + p["y_um"])

    # pin net: capacitor top plate -> met4 -> via stack -> met1 -> device pads
    rise = (108.0, pts["top"][1])
    _wire(cell, "met4", [pts["top"], rise], 1.0)
    via_stack(cell, *rise, "met1", "met4")
    trunk_y = 25.0
    _wire(cell, "met1", [rise, (rise[0], trunk_y)], 0.3)
    pads = [port["nfet.U0_G"], port["pfet.U0_G"]]
    if control is None:
        pads += [port["dn.CATHODE"], port["dp.ANODE"]]
    xs = [rise[0]] + [p[0] for p in pads]
    _wire(cell, "met1", [(min(xs), trunk_y), (max(xs), trunk_y)], 0.3)
    for px, py in pads:
        cell.square("mcon", px, py, 0.17)
        cell.square("met1", px, py, 0.40)
        _wire(cell, "met1", [(px, trunk_y), (px, py)], 0.3)
    cell.label("met1", "XIN", rise[0], trunk_y)

    # VSS: bottom plate (and the nfet-side diode's substrate tie) to a tap
    gx, gy = pts["bottom"]
    substrate_tap(cell, -12.0, gy - 0.085)
    cell.square("li1", -11.915, gy, 0.6)
    via_stack(cell, -11.915, gy, "li1", "met3")
    _wire(cell, "met3", [(-11.915, gy), (gx, gy)], 1.0)
    cell.label("li1", "VSS", -11.915, gy)
    if control is None:
        ax, ay = port["dn.ANODE"]
        via_stack(cell, ax, ay, "li1", "met2")
        _wire(cell, "met2", [(ax, ay), (ax, -5.0), (-11.915, -5.0), (-11.915, gy)], 0.4)
        cell.square("via1", -11.915, gy, 0.15)
        cell.label("li1", "VDD", *port["dp.CATHODE"])
    else:
        _comb(cell, control, rise, port)
    layout.write(str(path))


def _comb(cell: Cell, level: str, rise: tuple[float, float], port: dict) -> None:
    """A long comb on `level`, tied to the pin, far over every antenna limit."""
    x0, y0, teeth, length = 140.0, 20.0, 120, 60.0
    w = {"poly": 0.2, "li1": 0.2, "met1": 0.3, "met2": 0.3, "met3": 0.4, "met4": 0.4}[level]
    pitch = 2.5 * w if level in ("met3", "met4") else 3 * w
    for i in range(teeth):
        cell.rect(level, x0 + i * pitch, y0, x0 + i * pitch + w, y0 + length)
    cell.rect(level, x0, y0 - 1.0, x0 + (teeth - 1) * pitch + w, y0 + w)
    foot = (x0, y0 - 0.5)
    if level in ("poly", "li1"):
        # A poly or li1 antenna only counts if it reaches the gate without any
        # higher metal, so leave the nfet's tap ring on poly. This crosses tap
        # and is not design-legal; control cells are never DRC inputs.
        gx, gy = port["nfet.U0_G"]
        high = 45.0
        cell.rect("poly", gx - 0.15, gy, gx + 0.15, high + 0.15)
        end = x0 + 0.1 if level == "poly" else x0 - 2.0
        cell.rect("poly", gx - 0.15, high - 0.15, end, high + 0.15)
        if level == "li1":
            cell.square("poly", end, high, 0.6)
            cell.square("licon1", end, high, 0.17)
            _wire(cell, "li1", [(end, high), (x0 + 0.5, high)], 0.4)
    elif level == "met1":
        _wire(cell, "met1", [foot, (135.0, foot[1]), (135.0, 25.0), (rise[0], 25.0)], 0.3)
    else:
        via_stack(cell, *foot, "met1", level)
        _wire(cell, "met1", [foot, (135.0, foot[1]), (135.0, 25.0), (rise[0], 25.0)], 0.3)


def write_drc_control(path: Path) -> None:
    """Planted MiM violations on both levels; both DRC decks must flag them."""
    layout = _new_layout()
    cell = Cell(layout, "drc_control")
    for y, level in ((0.0, "m3"), (30.0, "m4")):
        bottom, plate, via, _ = LEVELS[level]
        via_um = TOP_VIA[level][0]
        cell.rect(bottom, 0, y, 30, y + 20)
        cell.rect(plate, 1, y + 1, 9, y + 9)
        cell.rect(plate, 9.5, y + 1, 17, y + 9)  # 0.5 um space
        cell.rect(plate, 19, y + 1, 19.5, y + 9)  # 0.5 um wide
        cell.square(via, 1.05 + via_um / 2, y + 5.0, via_um)  # 0.05 um enclosure
    layout.write(str(path))

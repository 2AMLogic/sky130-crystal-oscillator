"""Per-level perimeter-area antenna ratios from SkyWater's published table.

Exists because neither installed checker grades the poly level (`klt erc`
never does; Magic's `antennacheck` flags no poly antenna), and Magic reports a
li1 limit of 400 where the rule is 75. No diode credit is taken.

Source of limits and film thicknesses (FLT): google/skywater-pdk commit
7198cf647113, docs/rules/antenna/table-Ie-antenna-rules-s8p.csv, columns
"FLT" and "Max EA/A w/o diode". Conductor levels use perimeter x FLT / gate
area; cut levels use cut area / gate area. Each level is taken alone (not
cumulative), over the net as it exists when that level is patterned.
"""

from __future__ import annotations

import klayout.db as db

SOURCE = (
    "google/skywater-pdk@7198cf647113 docs/rules/antenna/table-Ie-antenna-rules-s8p.csv "
    "(Max EA/A w/o diode)"
)
# name, GDS layer, "wire" or "cut", limit, FLT um. Fabrication order.
LEVELS = [
    ("poly", (66, 20), "wire", 50, 0.18),
    ("licon1", (66, 44), "cut", 3, None),
    ("li1", (67, 20), "wire", 75, 0.10),
    ("mcon", (67, 44), "cut", 3, None),
    ("met1", (68, 20), "wire", 400, 0.35),
    ("via1", (68, 44), "cut", 6, None),
    ("met2", (69, 20), "wire", 400, 0.35),
    ("via2", (69, 44), "cut", 6, None),
    ("met3", (70, 20), "wire", 400, 0.80),
    ("via3", (70, 44), "cut", 6, None),
    ("met4", (71, 20), "wire", 400, 0.80),
]
DIFF, CAPM = (65, 20), (89, 44)


def check(gds: str) -> dict:
    """The worst ratio of each level over every net that holds a gate."""
    layout = db.Layout()
    layout.read(gds)
    top = layout.top_cell()

    def region(layer: tuple[int, int]) -> db.Region:
        r = db.Region(top.begin_shapes_rec(layout.layer(*layer)))
        r.merge()
        return r

    diff, capm = region(DIFF), region(CAPM)
    nodes: list[db.Region] = []  # one merged polygon each
    parent: list[int] = []
    wires: list[list[int]] = []  # node ids per wire level, bottom up

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    gates: dict[int, float] = {}  # poly node -> gate area um2
    results = {}
    pending_cut: db.Region | None = None
    for name, layer, kind, limit, flt in LEVELS:
        shapes = region(layer)
        amounts: dict[int, float] = {}
        if kind == "cut":
            if name == "via3":
                shapes = shapes - capm  # lands on the MiM top plate, not met3
            pending_cut = shapes
            below = wires[-1]
            for cut in shapes.each():
                one = db.Region(cut)
                for i in below:
                    if not (nodes[i] & one).is_empty():
                        root = find(i)
                        amounts[root] = amounts.get(root, 0.0) + one.area() * layout.dbu**2
                        break
        else:
            new = []
            for polygon in shapes.each():
                nodes.append(db.Region(polygon))
                parent.append(len(parent))
                new.append(len(nodes) - 1)
            if name == "poly":
                for i in new:
                    area = (nodes[i] & diff).area() * layout.dbu**2
                    if area:
                        gates[i] = area
            else:
                for cut in pending_cut.each():
                    one = db.Region(cut)
                    touched = [i for i in wires[-1] + new if not (nodes[i] & one).is_empty()]
                    for i in touched[1:]:
                        parent[find(i)] = find(touched[0])
            wires.append(new)
            for i in new:
                root = find(i)
                amounts[root] = amounts.get(root, 0.0) + nodes[i].perimeter() * layout.dbu * flt
        area_by_root: dict[int, float] = {}
        for i, area in gates.items():
            area_by_root[find(i)] = area_by_root.get(find(i), 0.0) + area
        ratios = [amounts.get(root, 0.0) / area for root, area in area_by_root.items()]
        worst = max(ratios, default=0.0)
        # grade the unrounded ratio; a net list without a gate grades nothing
        verdict = "no_gate" if not ratios else "violate" if worst > limit else "pass"
        results[name] = {"ratio": round(worst, 3), "limit": limit, "verdict": verdict}
    return {
        "source": SOURCE,
        "gate_area_um2": round(sum(gates.values()), 6),
        "levels": results,
        "violations": [n for n, r in results.items() if r["verdict"] == "violate"],
    }

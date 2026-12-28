"""Loaded crystal frequency across the MiM capacitance spread (pure Python).

    C_leg = C_mim + C_top_par + C_ext + C_pad + C_board + C_int   (each pin)
    C_L   = C_leg1 C_leg2 / (C_leg1 + C_leg2) = C_leg / 2         (equal legs)
    f_L   = f_s sqrt(1 + C_m / (C0 + C_L))
    f_s   = f_marked / sqrt(1 + C_m / (C0 + C_L_rated))
    ppm   = 1e6 (f_L / f_marked - 1)

C_ext, a fixed board capacitor per pin, is solved so that C_L = C_L_rated at
nominal MiM and nominal pad; it then stays fixed. All capacitances in pF.
"""

from __future__ import annotations

from math import sqrt

F_MARKED_HZ = 24e6
C_M = 0.0034
CRYSTALS = {"N": {"esr_ohm": 20, "c0": 1.2, "cl": 10.0}, "H": {"esr_ohm": 60, "c0": 5.0, "cl": 12.0}}
# assumed strays per pin
C_PAD = {"min": 1.0, "nom": 2.0, "max": 3.0}  # pad + ESD
C_BOARD = 0.5  # package and trace
C_INT = 0.5  # gate, clamps and on-chip wiring
BOARD_CAP_TOL = 0.05  # assumed tolerance of a board capacitor, for comparison only
# The trim option (not drawn): a binary bank on each pin beside the drawn
# capacitor, built from the same MiM, plus a fixed board capacitor per pin.
TRIM_BITS = 4
TRIM_BOARD_PF = 6.8
TRIM_BANK_PF = 4.8  # all bits on, nominal MiM
TRIM_PAD_STEPS = 200  # pad sweep resolution between min and max


def ppm(c_leg: float, c0: float, cl_rated: float) -> float:
    fs = F_MARKED_HZ / sqrt(1 + C_M / (c0 + cl_rated))
    return 1e6 * (fs * sqrt(1 + C_M / (c0 + c_leg / 2)) / F_MARKED_HZ - 1)


def spread(c_mim: dict, c_top_par: float) -> dict:
    """ppm at each MiM corner, per crystal, with the drawn capacitor on chip."""
    out = {}
    for name, x in CRYSTALS.items():
        fixed = c_top_par + C_BOARD + C_INT
        c_ext = 2 * x["cl"] - c_mim["nom"] - fixed - C_PAD["nom"]
        at = lambda mim, pad=C_PAD["nom"]: round(ppm(mim + fixed + c_ext + pad, x["c0"], x["cl"]), 3)
        out[name] = {
            "c_ext_pf": round(c_ext, 3),
            "mim_corner_ppm": {k: at(v) for k, v in c_mim.items()},
            "pad_range_ppm": {k: at(c_mim["nom"], v) for k, v in C_PAD.items()},
            "combined_extremes_ppm": [at(c_mim["high"], C_PAD["max"]), at(c_mim["low"], C_PAD["min"])],
        }
    return out


def trim(rel: dict, drawn: float, c_top_par: float) -> dict:
    """Sweep every code of the trim bank at each MiM corner, nominal crystal.

    The residual is the smallest |ppm| any code gives; the worst one is taken
    over the pad range. `covers` says that code 0 is never below the marked
    frequency and the top code never above it, so no corner runs out of bank.
    """
    n = CRYSTALS["N"]
    codes = range(2**TRIM_BITS)
    lsb = TRIM_BANK_PF / (2**TRIM_BITS - 1)

    def sweep(r: float, pad: float, board: float = TRIM_BOARD_PF) -> list[float]:
        fixed = c_top_par + C_BOARD + C_INT + pad + board
        return [ppm((drawn + k * lsb) * r + fixed, n["c0"], n["cl"]) for k in codes]

    lo, hi = C_PAD["min"], C_PAD["max"]
    pads = [lo + (hi - lo) * i / TRIM_PAD_STEPS for i in range(TRIM_PAD_STEPS + 1)]
    corners, covers, toleranced = {}, True, 0.0
    for name, r in rel.items():
        swept = [sweep(r, pad) for pad in pads]
        covers = covers and all(x[0] >= 0 >= x[-1] for x in swept)
        corners[name] = {
            "code_ppm_at_pad": {k: [round(v, 2) for v in sweep(r, pad)] for k, pad in C_PAD.items()},
            "worst_residual_ppm": round(max(min(map(abs, x)) for x in swept), 2),
        }
        for s in (-BOARD_CAP_TOL, BOARD_CAP_TOL):
            board = TRIM_BOARD_PF * (1 + s)
            toleranced = max(toleranced, max(min(map(abs, sweep(r, pad, board))) for pad in pads))
    return {
        "bits": TRIM_BITS,
        "c_board_per_pin_pf": TRIM_BOARD_PF,
        "trim_span_per_pin_pf": TRIM_BANK_PF,
        "lsb_pf": round(lsb, 3),
        "corners": corners,
        "covers": covers,
        "worst_residual_ppm": max(c["worst_residual_ppm"] for c in corners.values()),
        "worst_residual_ppm_with_board_tolerance": round(toleranced, 2),
    }


def options(rel: dict, c_mim: dict, c_top_par: float, pf_per_um2: float) -> dict:
    """Fixed on chip / board only / the drawn mix / a trim, for the comparison.

    `rel` is the MiM corner capacitance over nominal. `pf_per_um2` is the drawn
    capacitor's nominal value over its bounding-box area.
    """
    strays = c_top_par + C_BOARD + C_INT + C_PAD["nom"]
    out = {}
    # all load capacitance on chip, one value, sized for the nominal crystal
    n = CRYSTALS["N"]
    on = 2 * n["cl"] - strays
    out["fixed_on_chip"] = {
        "c_per_pin_pf": round(on, 3),
        "area_both_pins_um2": round(2 * on / pf_per_um2),
        "board_capacitors": 0,
        "mim_corner_ppm": {k: round(ppm(on * r + strays, n["c0"], n["cl"]), 2) for k, r in rel.items()},
        "other_rated_cl_ppm": {str(cl): round(ppm(on + strays, n["c0"], cl), 2) for cl in (8.0, 12.0)},
    }
    # no MiM on chip, so no top-plate parasitic
    bare = strays - c_top_par
    ext = 2 * n["cl"] - bare
    out["board_only"] = {
        "c_per_pin_pf": round(ext, 3),
        "area_both_pins_um2": 0,
        "board_capacitors": 2,
        "board_tolerance_ppm": {
            k: round(ppm(ext * (1 + s) + bare, n["c0"], n["cl"]), 2)
            for k, s in (("low", -BOARD_CAP_TOL), ("high", BOARD_CAP_TOL))
        },
    }
    # the drawn capacitor on chip plus a fixed board capacitor on each pin
    drawn = c_mim["nom"]
    board = 2 * n["cl"] - strays - drawn
    out["drawn_plus_board"] = {
        "c_on_chip_per_pin_pf": round(drawn, 3),
        "c_board_per_pin_pf": round(board, 3),
        "area_both_pins_um2": round(2 * drawn / pf_per_um2),
        "board_capacitors": 2,
        "mim_corner_ppm": {k: round(ppm(drawn * r + board + strays, n["c0"], n["cl"]), 2) for k, r in rel.items()},
        "board_tolerance_ppm": {
            k: round(ppm(drawn + board * (1 + s) + strays, n["c0"], n["cl"]), 2)
            for k, s in (("low", -BOARD_CAP_TOL), ("high", BOARD_CAP_TOL))
        },
    }
    # the same plus a small switched bank covering the MiM spread and pad range
    swept = trim(rel, drawn, c_top_par)
    out["drawn_plus_board_plus_trim"] = {
        **swept,
        "area_both_pins_um2_capacitors_only": round(2 * (drawn + TRIM_BANK_PF) / pf_per_um2),
        "board_capacitors": 2,
    }
    return out

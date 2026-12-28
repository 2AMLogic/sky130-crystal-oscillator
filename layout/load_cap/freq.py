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
    ext = 2 * n["cl"] - strays
    out["board_only"] = {
        "c_per_pin_pf": round(ext, 3),
        "area_both_pins_um2": 0,
        "board_capacitors": 2,
        "board_tolerance_ppm": {
            k: round(ppm(ext * (1 + s) + strays, n["c0"], n["cl"]), 2)
            for k, s in (("low", -BOARD_CAP_TOL), ("high", BOARD_CAP_TOL))
        },
    }
    # the drawn capacitor on chip plus a fixed board capacitor on each pin
    drawn = c_mim["nom"]
    board = ext - drawn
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
    span = drawn * (rel["high"] - rel["low"]) + (C_PAD["max"] - C_PAD["min"])
    bits = 4
    lsb = span / (2**bits - 1)
    out["drawn_plus_board_plus_trim"] = {
        "bits": bits,
        "trim_span_per_pin_pf": round(span, 3),
        "lsb_pf": round(lsb, 3),
        "area_both_pins_um2_capacitors_only": round(2 * (drawn + span) / pf_per_um2),
        "board_capacitors": 2,
        "residual_ppm_half_lsb": round(abs(ppm(ext + lsb / 2 + strays, n["c0"], n["cl"])), 2),
    }
    return out

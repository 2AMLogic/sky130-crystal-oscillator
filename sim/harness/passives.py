"""Independent resistor and capacitor corners on the sky130 combined library.

BLOCK-SPECIFIC. Every ``.lib`` section of
``libs.tech/combined/sky130.lib.spice`` includes *all* device families, so a
deck may include only one, and no section moves R or C alone. A passive corner
is therefore a *composed* section: the body of the PDK's nominal-passive MOS
section, with the resistor and/or capacitor parameter file swapped, written
into the deck in place of the ``.lib`` line. Nothing is included twice.

The legacy ``rescap/`` files exist only for both-nominal and both-extreme
pairs, so they follow R and C only when both are at extremes (which reproduces
the PDK's own ``ll``/``hh``/``hl``/``lh`` sections); with one axis nominal the
typical pair stays.

Importing this module registers ``<mos>_r<low|nom|high>_c<low|nom|high>``
corners and the ``res``, ``cap`` and ``rc-check`` corner sets.
"""

from __future__ import annotations

import os
from pathlib import Path

from .corners import CORNER_SETS, register_corner, register_corner_set
from .pdk import Pdk

LEVELS = ("low", "nom", "high")

_RES = "continuous/parameters_res_{}.spice"
_CAP = "continuous/parameters_cap_{}.spice"
_RESCAP_TYPICAL = "rescap/res_typical__cap_typical"


def section_name(mos: str, res: str, cap: str) -> str:
    """The corner's ``sections`` entry: the MOS section name alone when both
    passives are nominal, else ``<mos>+res=<level>+cap=<level>``."""
    if res not in LEVELS or cap not in LEVELS:
        raise ValueError(f"passive levels must be one of {LEVELS}, got res={res!r} cap={cap!r}")
    return mos if res == cap == "nom" else f"{mos}+res={res}+cap={cap}"


def library_section(text: str, name: str) -> list[str]:
    """The lines between ``.lib <name>`` and its ``.endl``."""
    body: list[str] | None = None
    for line in text.splitlines():
        words = line.split()
        if body is None:
            if len(words) == 2 and words[0].lower() == ".lib" and words[1] == name:
                body = []
        elif words and words[0].lower() == ".endl":
            return body
        else:
            body.append(line.strip())
    raise ValueError(f"no complete .lib section {name!r} in the model library")


def model_lines(pdk: Pdk, section: str) -> list[str]:
    """Deck lines that load the models of one ``Corner.sections`` entry."""
    library = Path(os.path.abspath(pdk.model_lib))
    if "+" not in section:
        return [f'.lib "{library}" {section}']

    mos, res_part, cap_part = section.split("+")
    res = res_part.removeprefix("res=")
    cap = cap_part.removeprefix("cap=")
    swaps = {}
    if res != "nom":
        swaps[_RES.format("nom")] = _RES.format(res)
    if cap != "nom":
        swaps[_CAP.format("nom")] = _CAP.format(cap)

    lines = [f"* composed from {library.name} section {mos}: res={res} cap={cap}"]
    swapped = set()
    for line in library_section(library.read_text(), mos):
        words = line.split()
        if not words or line.startswith("*"):
            continue
        keyword = words[0].lower()
        if keyword == ".param":
            lines.append(line)
            continue
        if keyword != ".include" or len(words) != 2:
            raise ValueError(f"{library}: unexpected line in section {mos!r}: {line!r}")
        target = words[1].strip("\"'")
        if target in swaps:
            swapped.add(target)
            target = swaps[target]
        elif "nom" not in (res, cap) and target.startswith(_RESCAP_TYPICAL):
            target = f"rescap/res_{res}__cap_{cap}" + target[len(_RESCAP_TYPICAL):]
        lines.append(f'.include "{library.parent / target}"')

    missing = sorted(set(swaps) - swapped)
    if missing:  # otherwise the "corner" would silently simulate nominal passives
        raise ValueError(
            f"{library}: section {mos!r} does not include {', '.join(missing)}"
        )
    return lines


def _register() -> None:
    for mos in CORNER_SETS["mos"]:
        for res in LEVELS:
            for cap in LEVELS:
                if res == cap == "nom":
                    continue
                register_corner(
                    f"{mos}_r{res}_c{cap}", (section_name(mos, res, cap),),
                    f"MOS {mos}, resistor {res}, capacitor {cap}",
                )
    res_only = ("tt_rlow_cnom", "tt_rhigh_cnom")
    cap_only = ("tt_rnom_clow", "tt_rnom_chigh")
    register_corner_set("res", ("tt", *res_only))
    register_corner_set("cap", ("tt", *cap_only))
    register_corner_set("rc-check", ("tt", *res_only, *cap_only))


_register()

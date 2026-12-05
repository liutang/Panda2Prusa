"""Bambu Studio mixed filaments -> PrusaSlicer ColorMix virtual extruders.

Bambu Studio (2.5+) saves a mixed filament as an ordinary filament slot with
``filament_is_mixed`` set; ``filament_mixed_components`` names the real filament
slots it blends ("1,2,3") and ``filament_mixed_sublayer_ratios`` how much of each
("0.2000,0.1500,0.6500"). Paint and part extruders refer to the mixed slot.

PrusaSlicer's ColorMix keeps blends in ``Metadata/Prusa_Slicer_full_spectrum.json``:
the physical tools with their colors, then virtual extruders numbered after them,
each listing physical tools and the share of each.

So the real filaments are mapped onto tool heads as usual, and every mixed filament
in use becomes a virtual extruder numbered after the printer's tool heads.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

FULL_SPECTRUM_JSON = "Metadata/Prusa_Slicer_full_spectrum.json"

# The most extruders the converter numbers blends up to. Paint strings could name
# many more (see paint.py), but PrusaSlicer with ColorMix has only been seen with
# virtual extruders up to 23, and Bambu Studio has at most 32 filaments.
MAX_EXTRUDER = 32

# Virtual extruders are numbered after the printer's physical tools; PrusaSlicer reads
# an id within the printer's tool count as that physical tool. Without a tool count,
# number after 8, the most a Prusa printer has (CORE One INDX 8T).
PRINTER_TOOLS = 8

# Tool head counts of Prusa printers: single tool, XL 2T, CORE One INDX 4T, MMU3 or
# XL 5T, CORE One INDX 8T.
TOOL_COUNTS = (1, 2, 4, 5, 8)

_SPACER_COLOR = "#808080"  # a tool head no filament is mapped to

# The producer named in a project with virtual extruders. PrusaSlicer 2.9.7-extended
# drops the virtual extruders of a project without print settings unless its
# Application reads "PrusaSlicer-<version>" (found by testing: the official 2.9.7
# source has no such check). The "+panda2prusa" build metadata keeps the converter
# named; PrusaSlicer's semver parser reads it as version 2.9.7.
APPLICATION = "PrusaSlicer-2.9.7+panda2prusa"


@dataclass
class Mix:
    slot: int  # the Bambu filament slot of the mixed filament
    components: list  # [(real filament slot, ratio)], ratios adding up to 1
    gradient: bool = False  # Bambu blends it along the height instead of evenly


def _split(value) -> list[str]:
    return [s.strip() for s in str(value or "").split(",") if s.strip()]


def parse_mixes(project_settings: dict) -> dict[int, Mix]:
    """The mixed filaments of a Bambu project, by 1-based slot.

    A mixed filament is kept only if it blends at least two different real (not
    mixed) filaments, which is what PrusaSlicer needs; ratios are normalized so they
    add up to 1, and missing ratios share evenly.
    """
    ps = project_settings or {}
    flags = ps.get("filament_is_mixed") or []
    comps = ps.get("filament_mixed_components") or []
    ratios = ps.get("filament_mixed_sublayer_ratios") or []
    gradients = ps.get("filament_mixed_gradient") or []
    mixed = {i + 1 for i, f in enumerate(flags) if str(f).strip() == "1"}
    count = len(flags)

    mixes: dict[int, Mix] = {}
    for slot in sorted(mixed):
        i = slot - 1
        try:
            parts = [int(c) for c in _split(comps[i] if i < len(comps) else "")]
            shares = [float(r) for r in _split(ratios[i] if i < len(ratios) else "")]
        except ValueError:
            continue
        if len(shares) != len(parts) or any(r < 0 for r in shares) or sum(shares) <= 0:
            shares = [1.0] * len(parts)
        merged: dict[int, float] = {}
        for c, r in zip(parts, shares):
            if 0 < c <= count and c not in mixed:
                merged[c] = merged.get(c, 0.0) + r
        total = sum(merged.values())
        if len(merged) < 2 or total <= 0:
            continue
        gradient = i < len(gradients) and str(gradients[i]).strip() == "1"
        mixes[slot] = Mix(slot, [(c, r / total) for c, r in merged.items()], gradient)
    return mixes


def split_used(used, mixes: dict) -> tuple[set, list]:
    """Split used filament slots into real filaments and mixed ones.

    The real filaments include every component of a mixed filament in use, since
    those must be loaded on a tool head too.
    """
    used_mixes = sorted(s for s in used if s in mixes)
    physical = {s for s in used if s not in mixes}
    for s in used_mixes:
        physical |= {c for c, _ in mixes[s].components}
    return physical, used_mixes


def assign_virtual(
    physical_map: dict, physical: set, used_mixes: list, printer_tools: int = PRINTER_TOOLS
) -> tuple[dict, int]:
    """Number the mixed filaments after the printer's tool heads.

    That is after tool ``printer_tools``, or after the highest tool head a real
    filament uses if that is higher. Returns the full {slot: extruder} map (real filaments mapped
    through ``physical_map``, unmapped ones keeping their number) and the number of
    physical tools the virtual extruders follow.
    """
    full = {s: e for s, e in physical_map.items() if s not in used_mixes}
    full.update({s: physical_map.get(s, s) for s in physical})
    tools = max([printer_tools, *(full[s] for s in physical)])
    for i, slot in enumerate(used_mixes, start=1):
        full[slot] = tools + i
    if used_mixes and tools + len(used_mixes) > MAX_EXTRUDER:
        raise ValueError(
            f"{len(used_mixes)} mixed filaments after tool head {tools} need extruders up to "
            f"{tools + len(used_mixes)}, but the converter numbers extruders only up to "
            f"{MAX_EXTRUDER}. Move the filaments onto lower tool heads."
        )
    return full, tools


def _color(colors: list, slot: int) -> str:
    c = colors[slot - 1] if 0 < slot <= len(colors) else ""
    return c[:7].upper() if isinstance(c, str) and c.startswith("#") and len(c) >= 7 else _SPACER_COLOR


def full_spectrum_json(
    mixes: dict, used_mixes: list, physical: set, full_map: dict, tools: int, colors: list
) -> str:
    """PrusaSlicer's ColorMix file for the mixed filaments in use."""
    on_tool = {full_map[slot]: slot for slot in physical}
    doc = {
        "physical_extruders": [
            {"color": _color(colors, on_tool[t]) if t in on_tool else _SPACER_COLOR, "id": t}
            for t in range(1, tools + 1)
        ],
        "version": 1,
        "virtual_extruders": [
            {
                "color": _color(colors, slot).lower(),
                "components": [
                    {"extruder": full_map[c], "ratio": round(r, 4)}
                    for c, r in sorted(mixes[slot].components, key=lambda cr: full_map[cr[0]])
                ],
                "id": full_map[slot],
                "kind": "fullspectrum",
            }
            for slot in used_mixes
        ],
    }
    return json.dumps(doc, indent=4)


def describe_mix(mix: Mix, name=lambda slot: str(slot)) -> str:
    """'1 20% + 2 15% + 3 65%', naming each component through ``name``."""
    return " + ".join(f"{name(c)} {round(r * 100)}%" for c, r in mix.components)

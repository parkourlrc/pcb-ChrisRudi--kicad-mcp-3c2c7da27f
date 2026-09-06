# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/pcb_stackup.py — Lagenaufbau aus der ``.kicad_pcb`` lesen.

Zweck:  Je Kupferlage die Dielektrikumshoehe zur naechsten Bezugsflaeche, das Er
        und die Kupferdicke — die Eingaben, ohne die eine Impedanzaussage raten waere.
Inputs: ``.kicad_pcb``-Text
Outputs: Dict je Kupferlage plus ``source``: "stackup" oder "fallback"
Deps:   stdlib (re)

KiCad schreibt den ``(stackup …)``-Block nur, wenn der Nutzer ihn im Board-Setup
konfiguriert hat. Fehlt er, liefert dieses Modul den branchenueblichen 1,6-mm-FR4-
Aufbau als Rueckfall und markiert das ueber ``source: "fallback"``. Der Aufrufer
MUSS das durchreichen: eine Impedanz aus geratenem Aufbau ist eine Schaetzung,
keine Pruefung, und darf nicht als solche berichtet werden.
"""

from __future__ import annotations

import re
from typing import Any

# Branchenueblicher Rueckfall: 1,6 mm FR4, 1 oz aussen.
FALLBACK_THICKNESS_MM = 1.6
FALLBACK_ER = 4.5
FALLBACK_COPPER_OZ = 1.0
# Loetstopplack ueber Aussenlagen — senkt die Microstrip-Impedanz spuerbar.
FALLBACK_SOLDERMASK_MM = 0.02
FALLBACK_SOLDERMASK_ER = 3.5

_COPPER_RE = re.compile(r"^(F\.Cu|B\.Cu|In\d+\.Cu)$")


def _layer_blocks(block: str) -> list[tuple[str, str]]:
    """``(layer "name" …)``-Eintraege ueber Klammertiefe abgrenzen.

    Regex reicht dafuer nicht: eine nicht-gierige Variante endet an der ersten
    schliessenden Klammer und liest dann die Werte des Nachbarn mit — genau der
    Fehler, der ein Kupferblatt mit dem Er des Prepregs darunter beschriftet.
    """
    out: list[tuple[str, str]] = []
    for m in re.finditer(r'\(layer\s+"([^"]+)"', block):
        depth = 0
        for idx in range(m.start(), len(block)):
            if block[idx] == "(":
                depth += 1
            elif block[idx] == ")":
                depth -= 1
                if depth == 0:
                    out.append((m.group(1), block[m.end():idx]))
                    break
    return out


def _num(block: str, key: str) -> float | None:
    m = re.search(rf"\({key}\s+([0-9.eE+-]+)\)", block)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_stackup(pcb_text: str) -> dict[str, Any]:
    """Lagenaufbau extrahieren.

    Returns:
        ``{source: "stackup"|"fallback", total_thickness_mm, layers: [...],
        copper_layers: [{name, index, internal, copper_mm, dielectric_mm,
        er, cover_mm, cover_er}], notes: [...]}``.

        ``dielectric_mm`` ist der Abstand zur naechstgelegenen Nachbarflaeche —
        also das, was die Impedanz bestimmt. ``cover_mm`` ist die Abdeckung
        darueber (Loetstopplack), 0 bei Innenlagen.
    """
    start = pcb_text.find("(stackup")
    if start == -1:
        return _fallback(pcb_text, "Kein (stackup)-Block im Board — "
                         "Board-Setup > Physical Stackup nie konfiguriert")

    # Block sauber ueber Klammertiefe abgrenzen; Regex reicht dafuer nicht.
    depth = 0
    end = start
    for idx in range(start, len(pcb_text)):
        if pcb_text[idx] == "(":
            depth += 1
        elif pcb_text[idx] == ")":
            depth -= 1
            if depth == 0:
                end = idx + 1
                break
    block = pcb_text[start:end]

    entries: list[dict[str, Any]] = []
    for name, body in _layer_blocks(block):
        type_m = re.search(r'\(type\s+"([^"]*)"\)', body)
        entries.append({
            "name": name,
            "type": type_m.group(1) if type_m else "",
            "thickness_mm": _num(body, "thickness"),
            "er": _num(body, "epsilon_r"),
        })
    if not entries:
        return _fallback(pcb_text, "(stackup)-Block vorhanden, aber ohne lesbare Lagen")

    coppers = _derive_copper(entries)
    if not coppers:
        return _fallback(pcb_text, "(stackup)-Block ohne Kupferlagen")

    total = sum(e["thickness_mm"] or 0.0 for e in entries)
    return {
        "source": "stackup",
        "total_thickness_mm": round(total, 4),
        "layers": entries,
        "copper_layers": coppers,
        "notes": [],
    }


def _derive_copper(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Je Kupferlage die angrenzende Dielektrikumshoehe und Abdeckung bestimmen."""
    out: list[dict[str, Any]] = []
    for i, e in enumerate(entries):
        if not _COPPER_RE.match(e["name"]):
            continue
        below = _neighbour(entries, i, +1)
        above = _neighbour(entries, i, -1)
        internal = e["name"].startswith("In")
        # Die naechste Bezugsflaeche liegt beim Microstrip darunter, bei der
        # Stripline auf beiden Seiten — wir nehmen den kleineren Abstand, weil
        # die naehere Flaeche die Impedanz dominiert.
        gaps = [g for g in (below, above) if g and g.get("dielectric")]
        if internal and len(gaps) == 2:
            die = min(g["thickness"] for g in gaps)
            er = next(g["er"] for g in gaps if g["thickness"] == die)
        elif gaps:
            die = gaps[0]["thickness"]
            er = gaps[0]["er"]
        else:
            die, er = FALLBACK_THICKNESS_MM / 2.0, FALLBACK_ER
        cover = above if (above and not internal and above.get("mask")) else None
        out.append({
            "name": e["name"],
            "index": len(out),
            "internal": internal,
            "copper_mm": e["thickness_mm"] or 0.035,
            "dielectric_mm": round(die, 4),
            "er": round(er, 3),
            "cover_mm": round(cover["thickness"], 4) if cover else 0.0,
            "cover_er": round(cover["er"], 3) if cover else 0.0,
        })
    return out


def _neighbour(entries: list[dict[str, Any]], i: int, step: int) -> dict[str, Any] | None:
    """Naechstes dielektrisches oder Maskenelement in Richtung ``step``."""
    j = i + step
    while 0 <= j < len(entries):
        e = entries[j]
        kind = (e.get("type") or "").lower()
        thick = e.get("thickness_mm")
        if thick:
            if "mask" in kind:
                return {"thickness": thick, "er": e.get("er") or FALLBACK_SOLDERMASK_ER,
                        "mask": True, "dielectric": False}
            if "core" in kind or "prepreg" in kind or "dielectric" in kind:
                return {"thickness": thick, "er": e.get("er") or FALLBACK_ER,
                        "mask": False, "dielectric": True}
        j += step
    return None


def _fallback(pcb_text: str, reason: str) -> dict[str, Any]:
    """Branchenueblicher 1,6-mm-FR4-Aufbau, ehrlich als Schaetzung markiert."""
    found = set(re.findall(r'"(F\.Cu|B\.Cu|In\d+\.Cu)"', pcb_text))
    # Physikalische Reihenfolge, nicht alphabetisch: F.Cu, In1..InN, B.Cu.
    inner_sorted = sorted((n for n in found if n.startswith("In")),
                          key=lambda n: int(n[2:].split(".")[0]))
    names = ([n for n in ("F.Cu",) if n in found] + inner_sorted
             + [n for n in ("B.Cu",) if n in found])
    if not names:
        names = ["F.Cu", "B.Cu"]
    inner = [n for n in names if n.startswith("In")]
    # Gleichmaessige Aufteilung der 1,6 mm auf die Zwischenraeume.
    gaps = max(len(names) - 1, 1)
    die = FALLBACK_THICKNESS_MM / gaps
    coppers = []
    for idx, name in enumerate(names):
        internal = name.startswith("In")
        coppers.append({
            "name": name,
            "index": idx,
            "internal": internal,
            "copper_mm": FALLBACK_COPPER_OZ * 0.035,
            "dielectric_mm": round(die, 4),
            "er": FALLBACK_ER,
            "cover_mm": 0.0 if internal else FALLBACK_SOLDERMASK_MM,
            "cover_er": 0.0 if internal else FALLBACK_SOLDERMASK_ER,
        })
    return {
        "source": "fallback",
        "total_thickness_mm": FALLBACK_THICKNESS_MM,
        "layers": [],
        "copper_layers": coppers,
        "inner_layer_count": len(inner),
        "notes": [
            reason,
            f"Angenommen: {FALLBACK_THICKNESS_MM} mm FR4, Er={FALLBACK_ER}, "
            f"{FALLBACK_COPPER_OZ} oz Kupfer, gleichmaessige Lagenverteilung. "
            "Jede Impedanzaussage daraus ist eine Schaetzung, keine Pruefung.",
        ],
    }

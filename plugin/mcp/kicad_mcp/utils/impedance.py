# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/impedance.py — IPC-2221A-Leitungsimpedanz (die reine Physik).

Zweck:  Wellenwiderstand einer Leiterbahn aus Geometrie + Dielektrikum, und die
        Umkehrung (welche Breite trifft eine Zielimpedanz). Reine Formeln, kein I/O.
Inputs: Breite/Dicke/Abstand in mm, relative Permittivitaet, Lagenart
Outputs: Ohm bzw. mm
Deps:   stdlib (math)

Warum das hier liegt und nicht als Tool: KiCads PCB-Rechner kann eine Geometrie
ausrechnen, die man ihm eintippt. Was er NICHT kann, ist das gebaute Board pruefen —
echter Lagenaufbau gegen echte Bahnbreiten der Diff-Paare. Dieses Modul ist die
Physik dafuer; die board-weite Bewertung macht ``tools/standards_tools.py``.

Formelgrundlage IPC-2221A Abschnitt 6.4 (die klassischen Naeherungen). Sie gelten
im Chartbereich; ausserhalb wird weiter gerechnet, aber ``valid`` meldet False —
kein stilles Klemmen, der Aufrufer entscheidet.

Genauigkeit: diese Naeherungen liegen typisch 5-10 % neben einem 2D-Feldloeser.
Fuer die Vorpruefung ("ist die Bahn ueberhaupt in der Naehe?") reicht das; fuer
die Fertigungsfreigabe gilt der Stackup-Report des Herstellers.
"""

from __future__ import annotations

import math
from typing import Any

# Gueltigkeitsfenster der IPC-2221A-Naeherungen.
_W_H_MIN, _W_H_MAX = 0.1, 3.0
_ER_MIN, _ER_MAX = 1.0, 15.0

# Kupferdicke je Unze in mm (1 oz/ft^2 = 1.378 mil = 0.0350 mm).
MM_PER_OZ = 0.03500


def copper_thickness_mm(copper_oz: float = 1.0) -> float:
    """Kupferdicke in mm fuer ein Kupfergewicht in oz/ft^2."""
    return max(0.0, copper_oz) * MM_PER_OZ


def _validity(width_mm: float, height_mm: float, er: float) -> tuple[bool, list[str]]:
    """Liegt die Geometrie im Chartbereich der Naeherung?"""
    notes: list[str] = []
    ok = True
    if height_mm <= 0 or width_mm <= 0:
        return False, ["Breite und Dielektrikumshoehe muessen groesser als 0 sein"]
    ratio = width_mm / height_mm
    if not _W_H_MIN <= ratio <= _W_H_MAX:
        ok = False
        notes.append(
            f"W/H = {ratio:.2f} liegt ausserhalb {_W_H_MIN}..{_W_H_MAX} "
            "(IPC-2221A-Gueltigkeitsfenster)"
        )
    if not _ER_MIN <= er <= _ER_MAX:
        ok = False
        notes.append(f"Er = {er:.2f} liegt ausserhalb {_ER_MIN}..{_ER_MAX}")
    return ok, notes


def microstrip_z0(
    width_mm: float,
    height_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
) -> dict[str, Any]:
    """Aussenlage ueber einer Bezugsflaeche (Surface Microstrip).

    ``height_mm`` ist der Abstand Bahn-Unterkante zur Bezugsflaeche.
    """
    t = copper_thickness_mm(copper_oz)
    valid, notes = _validity(width_mm, height_mm, er)
    denom = 0.8 * width_mm + t
    if denom <= 0 or height_mm <= 0:
        return {"z0_ohm": 0.0, "valid": False, "notes": notes + ["Geometrie entartet"]}
    z0 = (87.0 / math.sqrt(er + 1.41)) * math.log(5.98 * height_mm / denom)
    return {
        "z0_ohm": round(max(z0, 0.0), 2),
        "valid": valid and z0 > 0,
        "model": "microstrip",
        "notes": notes,
    }


def covered_microstrip_z0(
    width_mm: float,
    height_mm: float,
    cover_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
) -> dict[str, Any]:
    """Aussenlage mit Loetstopplack darueber.

    Die Abdeckung senkt die Impedanz, weil mehr Feld im Dielektrikum statt in
    Luft verlaeuft. Um wie viel, haengt von Lackdicke und -Er ab; die dafuer
    kursierenden Naeherungen konnten wir nicht gegen eine freie Primaerquelle
    pruefen. Statt eine ungepruefte Formel zu rechnen, liefern wir den
    unbeschichteten Wert und sagen, in welche Richtung er falsch liegt —
    typisch 2 bis 5 Prozent zu hoch. Konservativ ist das die richtige Seite:
    wer auf diesen Wert hin auslegt, landet leicht unter der Zielimpedanz,
    nicht darueber.
    """
    res = microstrip_z0(width_mm, height_mm, er, copper_oz)
    if cover_mm > 0:
        res["model"] = "microstrip_uncovered"
        res["notes"] = list(res.get("notes", [])) + [
            f"Loetstopplack ({cover_mm} mm) nicht modelliert — die reale "
            "Impedanz liegt typisch 2 bis 5 Prozent unter diesem Wert."
        ]
    return res


def stripline_z0(
    width_mm: float,
    plane_gap_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
) -> dict[str, Any]:
    """Innenlage mittig zwischen zwei Bezugsflaechen (symmetrische Stripline).

    ``plane_gap_mm`` ist der Abstand der beiden Flaechen zueinander.
    """
    t = copper_thickness_mm(copper_oz)
    valid, notes = _validity(width_mm, plane_gap_mm, er)
    denom = 0.67 * math.pi * (0.8 * width_mm + t)
    if denom <= 0 or plane_gap_mm <= 0:
        return {"z0_ohm": 0.0, "valid": False, "notes": notes + ["Geometrie entartet"]}
    z0 = (60.0 / math.sqrt(er)) * math.log(4.0 * plane_gap_mm / denom)
    return {
        "z0_ohm": round(max(z0, 0.0), 2),
        "valid": valid and z0 > 0,
        "model": "stripline",
        "notes": notes,
    }


def single_ended_z0(
    width_mm: float,
    height_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
    internal: bool = False,
    cover_mm: float = 0.0,
) -> dict[str, Any]:
    """Modellwahl nach Lagenart — der Einstieg fuer Aufrufer, die nur wissen,
    ob die Bahn innen oder aussen liegt."""
    if internal:
        return stripline_z0(width_mm, height_mm, er, copper_oz)
    return covered_microstrip_z0(width_mm, height_mm, cover_mm, er, copper_oz)


def differential_z(
    width_mm: float,
    spacing_mm: float,
    height_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
    internal: bool = False,
    cover_mm: float = 0.0,
) -> dict[str, Any]:
    """Kantengekoppeltes Paar: Differenzimpedanz aus Einzelimpedanz und Kopplung.

    Die Kopplung faellt exponentiell mit ``spacing_mm / height_mm`` — deshalb ist
    der Abstand zwischen den beiden Bahnen genauso wichtig wie ihre Breite, und
    deshalb bringt "einfach beide Bahnen schmaler machen" die Zielimpedanz nicht.
    """
    single = single_ended_z0(width_mm, height_mm, er, copper_oz, internal, cover_mm)
    z0 = single["z0_ohm"]
    ratio = spacing_mm / max(height_mm, 1e-9)
    if internal:
        z_diff = 2.0 * z0 * (1.0 - 0.347 * math.exp(-2.9 * ratio))
    else:
        z_diff = 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * ratio))
    return {
        "z_diff_ohm": round(max(z_diff, 0.0), 2),
        "z0_ohm": z0,
        "coupling_factor": round(z_diff / (2.0 * z0), 4) if z0 > 0 else 0.0,
        "valid": single["valid"],
        "model": ("stripline" if internal else "microstrip") + "_edge_coupled",
        "notes": single.get("notes", []),
    }


def solve_width_mm(
    target_ohm: float,
    height_mm: float,
    er: float = 4.5,
    copper_oz: float = 1.0,
    internal: bool = False,
    cover_mm: float = 0.0,
    spacing_mm: float = 0.0,
) -> dict[str, Any]:
    """Umkehrung: welche Bahnbreite trifft ``target_ohm``?

    Bisektion ueber die Breite — die Impedanz faellt monoton mit der Breite, also
    ist die Nullstelle eindeutig. ``spacing_mm > 0`` loest gegen die
    Differenzimpedanz statt gegen die Einzelimpedanz.

    Gibt ``found: False`` zurueck, wenn die Zielimpedanz im zulaessigen
    Breitenfenster nicht erreichbar ist — das ist die ehrliche Antwort, kein
    an den Rand geklemmter Wert.
    """
    if target_ohm <= 0 or height_mm <= 0:
        return {"found": False, "reason": "Zielimpedanz und Hoehe muessen > 0 sein"}

    def _z(w: float) -> float:
        if spacing_mm > 0:
            return differential_z(
                w, spacing_mm, height_mm, er, copper_oz, internal, cover_mm
            )["z_diff_ohm"]
        return single_ended_z0(w, height_mm, er, copper_oz, internal, cover_mm)["z0_ohm"]

    lo = _W_H_MIN * height_mm
    hi = _W_H_MAX * height_mm
    z_lo, z_hi = _z(lo), _z(hi)
    if not z_hi <= target_ohm <= z_lo:
        return {
            "found": False,
            "reason": (
                f"{target_ohm} Ohm liegt ausserhalb des erreichbaren Bereichs "
                f"{z_hi:.1f}..{z_lo:.1f} Ohm bei H={height_mm} mm und Er={er}. "
                "Lagenaufbau aendern (Dielektrikumshoehe), nicht die Breite."
            ),
            "achievable_ohm": [round(z_hi, 2), round(z_lo, 2)],
        }
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _z(mid) > target_ohm:
            lo = mid
        else:
            hi = mid
    width = 0.5 * (lo + hi)
    return {
        "found": True,
        "width_mm": round(width, 4),
        "achieved_ohm": round(_z(width), 2),
        "model": ("stripline" if internal else "microstrip")
        + ("_edge_coupled" if spacing_mm > 0 else ""),
    }

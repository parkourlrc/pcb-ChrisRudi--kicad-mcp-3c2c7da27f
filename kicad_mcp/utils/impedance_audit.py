# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/impedance_audit.py — Board-weite Impedanzbewertung (rein).

Zweck:  Echte Bahnbreiten und echter Lagenaufbau gegen Zielimpedanzen. Das ist
        die Schicht, die KiCads PCB-Rechner nicht hat: der rechnet eine Geometrie,
        die man eintippt, und weiss nichts vom gebauten Board.
Inputs: Tracks (Form aus ``pcb_tools._extract_all``), Lagenaufbau, Ziele
Outputs: Befund je Netz bzw. Paar, mit Konfidenz und Breitenvorschlag
Deps:   stdlib; ``utils/impedance.py`` (Physik)

Konfidenz wird mitgefuehrt, nicht unterschlagen: aus einem geratenen Lagenaufbau
kommt ``estimate``, aus einem konfigurierten ``stackup``. Ein Bericht, der beides
gleich aussehen laesst, ist die gefaehrlichere Variante von "keine Aussage".
"""

from __future__ import annotations

import statistics
from typing import Any

from kicad_mcp.utils.impedance import differential_z, single_ended_z0, solve_width_mm


def _segments_of(tracks: list[dict], net_no: int) -> list[dict]:
    return [t for t in tracks if t.get("net") == net_no]


def _midpoint(seg: dict) -> tuple[float, float]:
    s = seg.get("start") or [0.0, 0.0]
    e = seg.get("end") or [0.0, 0.0]
    return ((s[0] + e[0]) / 2.0, (s[1] + e[1]) / 2.0)


def dominant_width_mm(segments: list[dict]) -> float:
    """Die laengengewichtet vorherrschende Bahnbreite.

    Nicht der Mittelwert: ein Netz besteht typisch aus einer langen Strecke in
    Zielbreite plus kurzen Aufweitungen am Pad. Der Mittelwert wuerde die
    Aufweitungen einrechnen und die Bewertung verfaelschen.
    """
    by_width: dict[float, float] = {}
    for seg in segments:
        s = seg.get("start") or [0.0, 0.0]
        e = seg.get("end") or [0.0, 0.0]
        length = ((s[0] - e[0]) ** 2 + (s[1] - e[1]) ** 2) ** 0.5
        w = round(seg.get("width") or 0.0, 4)
        if w > 0:
            by_width[w] = by_width.get(w, 0.0) + length
    if not by_width:
        return 0.0
    return max(by_width.items(), key=lambda kv: kv[1])[0]


def pair_spacing_mm(seg_a: list[dict], seg_b: list[dict]) -> float:
    """Naeherung des Paarabstands: Median der kuerzesten Mittelpunktsabstaende.

    Der echte Abstand waere die Kante-zu-Kante-Distanz paralleler Abschnitte.
    Der Median der naechsten Nachbarn trifft das bei sauber gefuehrten Paaren
    gut und ist robust gegen Ausreisser an den Enden; Aufrufer bekommen das als
    ``approximate`` markiert.
    """
    if not seg_a or not seg_b:
        return 0.0
    mids_b = [_midpoint(s) for s in seg_b]
    dists: list[float] = []
    for sa in seg_a:
        ax, ay = _midpoint(sa)
        dists.append(min(((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
                         for bx, by in mids_b))
    return round(statistics.median(dists), 4)


def _layer_geometry(stackup: dict, layer: str) -> dict[str, Any]:
    """Dielektrikum, Er und Abdeckung fuer eine Kupferlage."""
    for entry in stackup.get("copper_layers", []):
        if entry["name"] == layer:
            return entry
    outer = [e for e in stackup.get("copper_layers", []) if not e["internal"]]
    return outer[0] if outer else {
        "internal": False, "dielectric_mm": 0.8, "er": 4.5,
        "cover_mm": 0.0, "copper_mm": 0.035,
    }


def audit(
    tracks: list[dict],
    net_names: dict,
    stackup: dict,
    targets: list[dict],
    copper_oz: float = 1.0,
    tolerance_pct: float = 10.0,
) -> dict[str, Any]:
    """Zielimpedanzen gegen das gebaute Board pruefen.

    Args:
        tracks: Segmente aus der Board-Extraktion.
        net_names: Netznummer -> Netzname.
        stackup: Ergebnis von ``pcb_stackup.parse_stackup``.
        targets: ``[{"nets": ["D_P","D_N"], "target_ohm": 90}, …]`` — ein Netz
            fuer Einzelimpedanz, zwei fuer ein Differenzpaar.
        copper_oz: Kupfergewicht, falls der Aufbau es nicht hergibt.
        tolerance_pct: erlaubte Abweichung, bevor ein Befund entsteht.

    Returns:
        ``{confidence, stackup_source, results: [...], violations: [...],
        notes: [...]}``. ``confidence`` ist ``measured`` bei konfiguriertem
        Lagenaufbau und ``estimate`` bei geratenem.
    """
    by_name = {name: no for no, name in (net_names or {}).items()}
    est = stackup.get("source") != "stackup"
    results: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []

    for target in targets or []:
        nets = [n for n in (target.get("nets") or []) if n]
        goal = float(target.get("target_ohm") or 0.0)
        if not nets or goal <= 0:
            continue
        segs = {n: _segments_of(tracks, by_name.get(n, -1)) for n in nets}
        missing = [n for n in nets if not segs[n]]
        if missing:
            results.append({"nets": nets, "target_ohm": goal, "status": "no_tracks",
                            "detail": f"Keine Leiterbahnen fuer {missing} gefunden"})
            continue

        first = segs[nets[0]]
        layer = first[0].get("layer", "F.Cu")
        geom = _layer_geometry(stackup, layer)
        width = dominant_width_mm(first)
        differential = len(nets) >= 2

        if differential:
            # Nur die Segmente in Zielbreite: die kurzen Aufweitungen am Pad
            # gehoeren nicht zur gefuehrten Strecke und wuerden den Median
            # des Paarabstands nach oben ziehen.
            run_a = [s for s in first if round(s.get("width") or 0, 4) == width] or first
            second = segs[nets[1]]
            w_b = dominant_width_mm(second)
            run_b = [s for s in second if round(s.get("width") or 0, 4) == w_b] or second
            spacing = pair_spacing_mm(run_a, run_b)
            calc = differential_z(width, spacing, geom["dielectric_mm"], geom["er"],
                                  copper_oz, geom["internal"], geom.get("cover_mm", 0.0))
            actual = calc["z_diff_ohm"]
            fix = solve_width_mm(goal, geom["dielectric_mm"], geom["er"], copper_oz,
                                 geom["internal"], geom.get("cover_mm", 0.0), spacing)
        else:
            spacing = 0.0
            calc = single_ended_z0(width, geom["dielectric_mm"], geom["er"],
                                   copper_oz, geom["internal"], geom.get("cover_mm", 0.0))
            actual = calc["z0_ohm"]
            fix = solve_width_mm(goal, geom["dielectric_mm"], geom["er"], copper_oz,
                                 geom["internal"], geom.get("cover_mm", 0.0))

        deviation = (actual - goal) / goal * 100.0 if goal else 0.0
        entry = {
            "nets": nets,
            "differential": differential,
            "layer": layer,
            "width_mm": width,
            "spacing_mm": spacing if differential else None,
            "spacing_is_approximate": differential,
            "dielectric_mm": geom["dielectric_mm"],
            "er": geom["er"],
            "target_ohm": goal,
            "actual_ohm": actual,
            "deviation_pct": round(deviation, 1),
            "model": calc.get("model"),
            "in_tolerance": abs(deviation) <= tolerance_pct,
            "formula_valid": calc.get("valid", False),
            "status": "ok" if abs(deviation) <= tolerance_pct else "off_target",
        }
        if fix.get("found") and not entry["in_tolerance"]:
            entry["suggested_width_mm"] = fix["width_mm"]
        elif not fix.get("found"):
            entry["fix_blocked"] = fix.get("reason")
        results.append(entry)
        if not entry["in_tolerance"]:
            violations.append(entry)

    notes = list(stackup.get("notes", []))
    if est:
        notes.append("Lagenaufbau geraten — Ergebnisse sind Schaetzungen. "
                     "Board-Setup > Physical Stackup konfigurieren, dann misst "
                     "diese Pruefung statt zu schaetzen.")
    if any(r.get("differential") for r in results):
        notes.append("Paarabstand ist der Median der naechsten Mittelpunktsabstaende, "
                     "nicht die exakte Kante-zu-Kante-Distanz.")
    violations.sort(key=lambda v: -abs(v["deviation_pct"]))
    return {
        "confidence": "estimate" if est else "measured",
        "stackup_source": stackup.get("source"),
        "tolerance_pct": tolerance_pct,
        "results": results,
        "violations": violations,
        "notes": notes,
    }

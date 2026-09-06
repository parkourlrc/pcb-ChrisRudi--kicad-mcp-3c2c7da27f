# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/fab_limits.py — Board gegen Fertigungsgrenzen pruefen (rein).

Zweck:  Was der Fab-Betrieb tatsaechlich fertigen kann, gegen das, was auf dem
        Board steht. Keine Norm-Interpretation — die vom Hersteller selbst
        veroeffentlichten Grenzen binden, nicht IPC.
Inputs: extrahierte Tracks/Vias/Masse (Form aus ``pcb_tools._extract_all``), Fab-Schluessel
Outputs: Befunde je Regel plus ehrliche Abdeckungsliste
Deps:   stdlib; Datensatz ``resources/data/fab_capabilities.json``

Der Bericht nennt ausdruecklich, was NICHT geprueft wurde (``not_checked``).
Eine Freigabe, die eine nicht gelaufene Pruefung verschweigt, ist gefaehrlicher
als gar keine Freigabe.
"""

from __future__ import annotations

import json
import os
from typing import Any

_DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "resources", "data", "fab_capabilities.json",
)

# Nicht geprueft, weil die Eingabedaten es nicht hergeben — offen benannt,
# nicht stillschweigend weggelassen.
NOT_CHECKED = {
    "clearance": "Kupferabstand Bahn-zu-Bahn — dafuer ist KiCads DRC zustaendig "
                 "(run_drc_check), nicht diese Vorpruefung.",
    "copper_to_edge": "Kupfer-zu-Platinenkante braucht die echte Umriss-Geometrie, "
                      "nicht nur die Bounding-Box.",
    "silkscreen": "Bestueckungsdruck-Breite und -Hoehe stecken in den Footprints, "
                  "nicht in den Leiterbahnen.",
}


def load_capabilities() -> dict[str, Any]:
    """Den datierten Fab-Datensatz laden."""
    with open(_DATA, encoding="utf-8") as fh:
        return json.load(fh)


def list_fabs() -> list[str]:
    """Verfuegbare Fab-Schluessel."""
    return sorted(load_capabilities()["fabs"])


def _grid_hole_pairs(vias: list[dict], min_dist: float) -> list[tuple[int, int, float]]:
    """Zu nah beieinander liegende Bohrungen — ueber Raster-Buckets statt O(n^2).

    Die Zellgroesse ist der Grenzabstand, also kann ein Verstoss nur zwischen
    Nachbarzellen auftreten; damit bleibt die Suche linear in der Via-Zahl.
    """
    if min_dist <= 0 or len(vias) < 2:
        return []
    buckets: dict[tuple[int, int], list[int]] = {}
    for i, v in enumerate(vias):
        pos = v.get("position") or [0.0, 0.0]
        key = (int(pos[0] // min_dist), int(pos[1] // min_dist))
        buckets.setdefault(key, []).append(i)
    hits: list[tuple[int, int, float]] = []
    seen: set[tuple[int, int]] = set()
    for (cx, cy), idxs in buckets.items():
        neighbours: list[int] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                neighbours.extend(buckets.get((cx + dx, cy + dy), ()))
        for i in idxs:
            pi = vias[i].get("position") or [0.0, 0.0]
            for j in neighbours:
                if j <= i:
                    continue
                pair = (i, j)
                if pair in seen:
                    continue
                pj = vias[j].get("position") or [0.0, 0.0]
                # Rand-zu-Rand, nicht Mitte-zu-Mitte: die Bohrungen selbst
                # muessen den Abstand halten, nicht ihre Mittelpunkte.
                centre = ((pi[0] - pj[0]) ** 2 + (pi[1] - pj[1]) ** 2) ** 0.5
                gap = centre - (vias[i].get("drill", 0.0) + vias[j].get("drill", 0.0)) / 2.0
                if gap < min_dist:
                    seen.add(pair)
                    hits.append((i, j, round(gap, 4)))
    return sorted(hits, key=lambda h: h[2])


def audit_board(
    tracks: list[dict],
    vias: list[dict],
    net_names: dict,
    fab: str = "jlcpcb",
    board_thickness_mm: float = 0.0,
) -> dict[str, Any]:
    """Board gegen die Grenzen eines Fab-Betriebs pruefen.

    Args:
        tracks: ``[{start, end, width, layer, net}, …]``
        vias: ``[{position, size, drill, net}, …]``
        net_names: Netznummer -> Netzname.
        fab: Schluessel aus ``fab_capabilities.json`` (``jlcpcb``, ``pcbway``).
        board_thickness_mm: Gesamtdicke aus dem Lagenaufbau; 0 = nicht pruefen.

    Returns:
        ``{fab, process, source_url, snapshot_date, violations: [...],
        checked: [...], not_checked: {...}, summary: {...}}`` —
        Verstoesse nach Schwere sortiert (groesste Unterschreitung zuerst).
    """
    caps = load_capabilities()
    if fab not in caps["fabs"]:
        return {"error": f"Unbekannter Fab '{fab}'. Verfuegbar: {list_fabs()}"}
    spec = caps["fabs"][fab]
    violations: list[dict[str, Any]] = []

    min_w = spec["min_track_width_mm"]
    for seg in tracks or []:
        w = seg.get("width") or 0.0
        if 0 < w < min_w:
            violations.append({
                "rule": "min_track_width",
                "net": net_names.get(seg.get("net"), ""),
                "layer": seg.get("layer", ""),
                "actual_mm": round(w, 4),
                "limit_mm": min_w,
                "deficit_mm": round(min_w - w, 4),
                "at": seg.get("start"),
            })

    min_drill = spec["min_via_drill_mm"]
    min_dia = spec["min_via_diameter_mm"]
    min_ring = spec["min_annular_ring_mm"]
    for via in vias or []:
        size = via.get("size") or 0.0
        drill = via.get("drill") or 0.0
        net = net_names.get(via.get("net"), "")
        if 0 < drill < min_drill:
            violations.append({
                "rule": "min_via_drill", "net": net, "actual_mm": round(drill, 4),
                "limit_mm": min_drill, "deficit_mm": round(min_drill - drill, 4),
                "at": via.get("position"),
            })
        if 0 < size < min_dia:
            violations.append({
                "rule": "min_via_diameter", "net": net, "actual_mm": round(size, 4),
                "limit_mm": min_dia, "deficit_mm": round(min_dia - size, 4),
                "at": via.get("position"),
            })
        if size > 0 and drill > 0:
            ring = (size - drill) / 2.0
            if ring < min_ring:
                violations.append({
                    "rule": "min_annular_ring", "net": net, "actual_mm": round(ring, 4),
                    "limit_mm": min_ring, "deficit_mm": round(min_ring - ring, 4),
                    "at": via.get("position"),
                })

    for i, j, gap in _grid_hole_pairs(vias or [], spec["min_hole_to_hole_mm"]):
        violations.append({
            "rule": "min_hole_to_hole",
            "net": net_names.get(vias[i].get("net"), ""),
            "actual_mm": gap, "limit_mm": spec["min_hole_to_hole_mm"],
            "deficit_mm": round(spec["min_hole_to_hole_mm"] - gap, 4),
            "at": vias[i].get("position"), "other_at": vias[j].get("position"),
        })

    lo, hi = spec["board_thickness_mm"]
    if board_thickness_mm and not lo <= board_thickness_mm <= hi:
        violations.append({
            "rule": "board_thickness", "actual_mm": round(board_thickness_mm, 3),
            "limit_mm": [lo, hi],
            "deficit_mm": round(min(abs(board_thickness_mm - lo),
                                    abs(board_thickness_mm - hi)), 3),
        })

    violations.sort(key=lambda v: -(v.get("deficit_mm") or 0.0))
    by_rule: dict[str, int] = {}
    for v in violations:
        by_rule[v["rule"]] = by_rule.get(v["rule"], 0) + 1
    return {
        "fab": fab,
        "display_name": spec["display_name"],
        "process": spec["process"],
        "source_url": spec["source_url"],
        "snapshot_date": caps["snapshot_date"],
        "disclaimer": caps["disclaimer"],
        "checked": ["min_track_width", "min_via_drill", "min_via_diameter",
                    "min_annular_ring", "min_hole_to_hole"]
        + (["board_thickness"] if board_thickness_mm else []),
        "not_checked": NOT_CHECKED,
        "violations": violations,
        "summary": {
            "track_count": len(tracks or []),
            "via_count": len(vias or []),
            "violation_count": len(violations),
            "by_rule": by_rule,
        },
        "fab_notes": spec.get("notes", []),
    }

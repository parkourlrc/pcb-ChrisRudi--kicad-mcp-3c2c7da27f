# SPDX-License-Identifier: GPL-3.0-or-later
"""Normen-Vorpruefung: Impedanz-Physik, Lagenaufbau, Fab-Grenzen, Tools.

Die Physik wird gegen Lehrbuchwerte geprueft (0,33 mm auf 0,2 mm FR4 sind die
klassischen 50 Ohm), die Umkehrung gegen sich selbst (Breite -> Impedanz ->
Breite), und die Tools auf ihre Fehlerpfade. Wichtigster Test:
``test_estimate_confidence_when_no_stackup`` — ein geratener Lagenaufbau darf
niemals als Messung durchgehen.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile

import pytest

from kicad_mcp.utils import impedance as imp
from kicad_mcp.utils.fab_limits import audit_board, list_fabs, load_capabilities
from kicad_mcp.utils.impedance_audit import audit, dominant_width_mm
from kicad_mcp.utils.pcb_stackup import parse_stackup


# --- Physik ----------------------------------------------------------------

def test_microstrip_matches_textbook_50_ohm():
    """0,33 mm ueber 0,2 mm FR4 ist die klassische 50-Ohm-Geometrie."""
    z = imp.microstrip_z0(0.33, 0.2, 4.5)["z0_ohm"]
    assert 48.0 <= z <= 52.0, z


def test_stripline_is_lower_than_microstrip():
    """Beidseitig von Dielektrikum umgeben sinkt die Impedanz."""
    ms = imp.microstrip_z0(0.2, 0.4, 4.3)["z0_ohm"]
    sl = imp.stripline_z0(0.2, 0.4, 4.3)["z0_ohm"]
    assert sl < ms


def test_soldermask_is_declared_not_guessed():
    """Ungepruefte Physik wird benannt, nicht gerechnet. Der Lack senkt die
    Impedanz; um wie viel, liess sich nicht gegen eine freie Primaerquelle
    pruefen — also steht die Richtung in den Notizen statt einer Fantasiezahl."""
    res = imp.covered_microstrip_z0(0.3, 0.2, 0.02, 4.5)
    assert res["z0_ohm"] == imp.microstrip_z0(0.3, 0.2, 4.5)["z0_ohm"]
    assert any("Loetstopplack" in n for n in res["notes"])


def test_wider_spacing_raises_differential_impedance():
    """Weniger Kopplung heisst hoehere Differenzimpedanz."""
    tight = imp.differential_z(0.25, 0.15, 0.2)["z_diff_ohm"]
    loose = imp.differential_z(0.25, 0.60, 0.2)["z_diff_ohm"]
    assert loose > tight


@pytest.mark.parametrize("target", [45.0, 50.0, 60.0, 75.0])
def test_solve_width_round_trip(target):
    """Umkehrung und Vorwaertsrechnung muessen sich treffen."""
    res = imp.solve_width_mm(target, 0.2, 4.5)
    assert res["found"], res
    back = imp.microstrip_z0(res["width_mm"], 0.2, 4.5)["z0_ohm"]
    assert abs(back - target) < 1.0


def test_solve_reports_unreachable_instead_of_clamping():
    """Ein nicht erreichbares Ziel wird benannt, nicht an den Rand geklemmt."""
    res = imp.solve_width_mm(300.0, 0.2, 4.5)
    assert res["found"] is False
    assert "ausserhalb" in res["reason"]
    assert res["achievable_ohm"][0] < 300.0


def test_out_of_chart_geometry_flagged_not_silently_accepted():
    res = imp.microstrip_z0(5.0, 0.1, 4.5)   # W/H = 50, weit ausserhalb
    assert res["valid"] is False
    assert res["notes"]


# --- Lagenaufbau -----------------------------------------------------------

def test_fallback_when_no_stackup_block():
    st = parse_stackup('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)))')
    assert st["source"] == "fallback"
    assert st["notes"], "Der Rueckfall muss begruendet werden"
    assert [c["name"] for c in st["copper_layers"]] == ["F.Cu", "B.Cu"]


def test_fallback_orders_layers_physically_not_alphabetically():
    st = parse_stackup('"F.Cu" "In1.Cu" "In2.Cu" "B.Cu"')
    assert [c["name"] for c in st["copper_layers"]] == [
        "F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    assert [c["internal"] for c in st["copper_layers"]] == [False, True, True, False]


def test_configured_stackup_is_read_and_marked_measured():
    text = '''(setup (stackup
      (layer "F.Cu" (type "copper") (thickness 0.035))
      (layer "dielectric 1" (type "core") (thickness 0.2) (epsilon_r 4.2))
      (layer "B.Cu" (type "copper") (thickness 0.035))
    ))'''
    st = parse_stackup(text)
    assert st["source"] == "stackup"
    front = [c for c in st["copper_layers"] if c["name"] == "F.Cu"][0]
    assert front["dielectric_mm"] == pytest.approx(0.2)
    assert front["er"] == pytest.approx(4.2)


# --- Impedanz-Bewertung ----------------------------------------------------

def _pair_tracks():
    return [
        {"start": [0, 0], "end": [10, 0], "width": 0.25, "layer": "F.Cu", "net": 1},
        {"start": [0, 0.2], "end": [10, 0.2], "width": 0.25, "layer": "F.Cu", "net": 2},
        {"start": [10, 0], "end": [10.4, 0], "width": 0.8, "layer": "F.Cu", "net": 1},
    ]


def test_dominant_width_ignores_short_pad_flares():
    """Laengengewichtet, nicht gemittelt — sonst zieht die Aufweitung mit."""
    assert dominant_width_mm(_pair_tracks()[::2]) == 0.25


def test_pair_spacing_uses_the_guided_run():
    tracks = _pair_tracks()
    st = parse_stackup('"F.Cu" "B.Cu"')
    res = audit(tracks, {1: "USB_DP", 2: "USB_DM"}, st,
                [{"nets": ["USB_DP", "USB_DM"], "target_ohm": 90}])
    assert res["results"][0]["spacing_mm"] == pytest.approx(0.2)


def test_estimate_confidence_when_no_stackup():
    """Kernregel: geratener Aufbau darf nie als Messung durchgehen."""
    res = audit(_pair_tracks(), {1: "A", 2: "B"}, parse_stackup('"F.Cu" "B.Cu"'),
                [{"nets": ["A", "B"], "target_ohm": 90}])
    assert res["confidence"] == "estimate"
    assert any("geraten" in n for n in res["notes"])


def test_measured_confidence_with_configured_stackup():
    text = '''(setup (stackup
      (layer "F.Cu" (type "copper") (thickness 0.035))
      (layer "d1" (type "core") (thickness 0.2) (epsilon_r 4.5))
      (layer "B.Cu" (type "copper") (thickness 0.035))
    ))'''
    res = audit(_pair_tracks(), {1: "A", 2: "B"}, parse_stackup(text),
                [{"nets": ["A", "B"], "target_ohm": 90}])
    assert res["confidence"] == "measured"


def test_missing_net_reported_not_silently_skipped():
    res = audit(_pair_tracks(), {1: "A", 2: "B"}, parse_stackup('"F.Cu" "B.Cu"'),
                [{"nets": ["NOPE"], "target_ohm": 50}])
    assert res["results"][0]["status"] == "no_tracks"


# --- Fab-Grenzen -----------------------------------------------------------

def test_capability_snapshot_is_dated_and_sourced():
    caps = load_capabilities()
    assert caps["snapshot_date"] and caps["disclaimer"]
    for spec in caps["fabs"].values():
        assert spec["source_url"].startswith("https://")


def test_violations_found_and_sorted_worst_first():
    tracks = [{"start": [0, 0], "end": [1, 0], "width": 0.05,
               "layer": "F.Cu", "net": 1}]
    vias = [{"position": [0, 0], "size": 0.3, "drill": 0.15, "net": 1}]
    res = audit_board(tracks, vias, {1: "GND"}, "jlcpcb")
    rules = [v["rule"] for v in res["violations"]]
    assert "min_track_width" in rules and "min_via_drill" in rules
    deficits = [v["deficit_mm"] for v in res["violations"]]
    assert deficits == sorted(deficits, reverse=True)


def test_clean_board_has_no_violations():
    tracks = [{"start": [0, 0], "end": [1, 0], "width": 0.25,
               "layer": "F.Cu", "net": 1}]
    vias = [{"position": [0, 0], "size": 0.8, "drill": 0.4, "net": 1},
            {"position": [5, 5], "size": 0.8, "drill": 0.4, "net": 1}]
    res = audit_board(tracks, vias, {1: "GND"}, "jlcpcb")
    assert res["violations"] == []


def test_hole_to_hole_uses_edge_distance():
    """Rand-zu-Rand, nicht Mitte-zu-Mitte — sonst waeren grosse Bohrungen zu gut."""
    vias = [{"position": [0, 0], "size": 0.8, "drill": 0.4, "net": 1},
            {"position": [0.6, 0], "size": 0.8, "drill": 0.4, "net": 1}]
    res = audit_board([], vias, {1: "GND"}, "jlcpcb")
    assert [v["rule"] for v in res["violations"]] == ["min_hole_to_hole"]


def test_not_checked_is_declared():
    """Verschwiegene Luecken sind gefaehrlicher als benannte."""
    res = audit_board([], [], {}, "jlcpcb")
    assert set(res["not_checked"]) >= {"clearance", "copper_to_edge", "silkscreen"}


def test_unknown_fab_named_with_alternatives():
    res = audit_board([], [], {}, "nope")
    assert "Unbekannter Fab" in res["error"]
    assert set(list_fabs()) == {"jlcpcb", "pcbway"}


# --- Tools -----------------------------------------------------------------

def _tools():
    from mcp.server.fastmcp import FastMCP
    from kicad_mcp.tools.standards_tools import register_standards_tools
    mcp = FastMCP("t")
    register_standards_tools(mcp)
    return {t.name: t for t in asyncio.run(mcp.list_tools())}


def _call(name, **kw):
    from mcp.server.fastmcp import FastMCP
    from kicad_mcp.tools.standards_tools import register_standards_tools
    mcp = FastMCP("t")
    register_standards_tools(mcp)
    return asyncio.run(mcp.call_tool(name, kw))


def test_both_tools_registered():
    assert {"audit_impedance", "check_fab_limits"} <= set(_tools())


def test_missing_file_is_an_error_not_a_crash():
    out = _call("audit_impedance", pcb_path="/nope/none.kicad_pcb")
    payload = json.loads(out[0][0].text) if isinstance(out, tuple) else out
    assert "not found" in json.dumps(payload)


def test_bad_targets_json_reported():
    with tempfile.TemporaryDirectory() as tmp:
        pcb = os.path.join(tmp, "b.kicad_pcb")
        with open(pcb, "w", encoding="utf-8") as fh:
            fh.write("(kicad_pcb)")
        out = _call("audit_impedance", pcb_path=pcb, targets="{nope")
        assert "JSON" in json.dumps(out, default=str)

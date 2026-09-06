# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/tools/standards_tools.py — Normen-Vorpruefung auf dem echten Board.

Zweck:  Zwei board-weite Pruefungen, die KiCad nicht hat — Zielimpedanz gegen den
        gebauten Lagenaufbau, und Fertigungsgrenzen des Fab-Betriebs gegen die
        tatsaechlichen Bahnen und Bohrungen.
Inputs: ``.kicad_pcb``-Pfad, Ziele/Fab als primitive Argumente bzw. JSON-String
Outputs: Dict mit ``success`` plus Befunden, Konfidenz und Abdeckungsliste
Deps:   utils/impedance_audit, utils/pcb_stackup, utils/fab_limits, tools/pcb_tools

Abgrenzung zu KiCad (CLAUDE.md: nichts nachbauen, was KiCad schon kann): KiCads
PCB-Rechner rechnet EINE Geometrie, die man ihm eintippt, und KiCads DRC prueft
gegen die im Projekt hinterlegten Regeln. Beide wissen nichts davon, ob die
Diff-Paare des Boards ihre Zielimpedanz treffen oder ob der ausgewaehlte Fab-
Betrieb die Bohrungen ueberhaupt fertigen kann. Genau diese Luecke fuellt dieses
Modul — semantisch und board-weit, nicht als Rechner.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from mcp.server.fastmcp import Context

from kicad_mcp.utils.bus_infer import group_buses
from kicad_mcp.utils.fab_limits import audit_board, list_fabs
from kicad_mcp.utils.impedance_audit import audit as impedance_audit
from kicad_mcp.utils.path_env import to_local_path
from kicad_mcp.utils.pcb_stackup import parse_stackup

logger = logging.getLogger(__name__)


def _net_name_map(data: dict) -> dict:
    """Netznummer -> Netzname aus der Board-Extraktion."""
    out: dict = {}
    for net in data.get("nets") or []:
        if isinstance(net, dict):
            num = net.get("number", net.get("code"))
            name = net.get("name", "")
            if num is not None:
                out[num] = name
    return out


def _auto_targets(net_names: dict, default_ohm: float) -> list[dict]:
    """Differenzpaare aus den Netznamen ableiten (teilt ``bus_infer`` mit
    ``list_bus_members`` — eine Erkennung, nicht zwei)."""
    out: list[dict] = []
    for group in group_buses(list(net_names.values())):
        if group.get("kind") == "diffpair" and len(group.get("nets", [])) == 2:
            out.append({"nets": list(group["nets"]), "target_ohm": default_ohm})
    return out


def register_standards_tools(mcp: FastMCP) -> None:
    """Register the standards / manufacturability pre-check tools."""

    @mcp.tool()
    async def audit_impedance(
        pcb_path: str,
        targets: str = "[]",
        default_diff_ohm: float = 0.0,
        copper_oz: float = 1.0,
        tolerance_pct: float = 10.0,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Check every controlled-impedance net on a board against its target impedance.

        Use this when the user asks whether their USB, Ethernet, HDMI, CAN or any
        other differential pair "is actually 90 ohms", whether the traces are wide
        enough for a target impedance, or before sending a board with high-speed
        signals to fabrication. This reads the board's REAL stackup and the REAL
        dominant trace width per net, so it answers for the board that exists — not
        for a geometry you typed into a calculator. Don't use KiCad's PCB Calculator
        for this: it computes one hand-entered geometry and knows nothing about your
        nets. Don't compute it yourself from the file either — dielectric height,
        solder-mask coverage and inner-vs-outer layer choice all change the answer.

        Every result carries a confidence: ``measured`` when the board has a
        configured physical stackup, ``estimate`` when it does not and standard
        1.6 mm FR4 had to be assumed. Report that distinction — an impedance from a
        guessed stackup is not a verification.

        Args:
            pcb_path: ``.kicad_pcb`` file (WSL or Windows path).
            targets: JSON list ``[{"nets": ["USB_DP","USB_DM"], "target_ohm": 90},
                {"nets": ["CLK"], "target_ohm": 50}]``. One net means single-ended,
                two means a differential pair.
            default_diff_ohm: When ``targets`` is empty and this is greater than 0,
                every auto-detected differential pair is checked against this value.
            copper_oz: Copper weight, used when the stackup does not state it.
            tolerance_pct: Allowed deviation before a net counts as off-target.

        Returns:
            ``{success, pcb_path, confidence, stackup_source, results: [...],
            violations: [...], notes: [...]}``. Each result carries the measured
            width, the pair spacing, the computed impedance, the deviation in
            percent and — when off target — ``suggested_width_mm``, or
            ``fix_blocked`` when no width can reach the target on this stackup.
        """
        pcb_path = to_local_path(pcb_path)
        if not Path(pcb_path).exists():
            return {"success": False, "error": f"PCB file not found: {pcb_path}"}
        try:
            parsed = json.loads(targets or "[]")
        except json.JSONDecodeError as exc:
            return {"success": False, "error": f"targets ist kein gueltiges JSON: {exc}"}
        if not isinstance(parsed, list):
            return {"success": False, "error": "targets muss eine JSON-Liste sein"}

        from kicad_mcp.tools.pcb_tools import extract_board  # spaet: zirkularer Import

        try:
            data = await asyncio.to_thread(extract_board, pcb_path)
            text = await asyncio.to_thread(
                lambda: Path(pcb_path).read_text(encoding="utf-8", errors="replace")
            )
        except Exception as exc:  # pragma: no cover - I/O-Rand
            logger.warning("Board konnte nicht gelesen werden: %s", exc)
            return {"success": False, "error": f"Board konnte nicht gelesen werden: {exc}"}

        net_names = _net_name_map(data)
        if not parsed and default_diff_ohm > 0:
            parsed = _auto_targets(net_names, default_diff_ohm)
        if not parsed:
            return {
                "success": True,
                "pcb_path": pcb_path,
                "results": [],
                "violations": [],
                "detected_pairs": [g["nets"] for g in group_buses(list(net_names.values()))
                                   if g.get("kind") == "diffpair"],
                "notes": ["Keine Ziele angegeben und kein default_diff_ohm gesetzt — "
                          "ohne Zielimpedanz gibt es keine Bewertung, nur die Liste "
                          "der erkannten Paare."],
            }

        result = impedance_audit(
            data.get("tracks") or [], net_names, parse_stackup(text),
            parsed, copper_oz, tolerance_pct,
        )
        result["success"] = True
        result["pcb_path"] = pcb_path
        result["violation_count"] = len(result["violations"])
        return result

    @mcp.tool()
    async def check_fab_limits(
        pcb_path: str,
        fab: str = "jlcpcb",
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Check a board against a fab house's own published manufacturing limits.

        Use this before ordering boards, when the user asks "can JLCPCB make this",
        "is this manufacturable", "will my vias be too small", or wants a pre-flight
        before uploading Gerbers. This compares the real tracks and vias on the board
        against the capability values the fab house publishes itself — track width,
        via drill, via diameter, annular ring, hole-to-hole spacing and board
        thickness. Those vendor limits are what actually binds production; the IPC
        tables do not.

        This is not a replacement for ``run_drc_check``. KiCad's DRC tests the rules
        stored in your project, which are only as good as what someone typed into
        Board Setup. This tool tests against the fab's numbers regardless of what the
        project has configured, which is the mismatch that gets boards rejected.

        The result names what was NOT checked (``not_checked``) instead of quietly
        omitting it — a clean report that hides a skipped check is worse than no
        report. Copper-to-edge and trace-to-trace clearance are deliberately left to
        KiCad's DRC.

        Args:
            pcb_path: ``.kicad_pcb`` file (WSL or Windows path).
            fab: Fab house key. Currently ``jlcpcb`` or ``pcbway``.

        Returns:
            ``{success, pcb_path, fab, display_name, process, source_url,
            snapshot_date, violations: [...], checked: [...], not_checked: {...},
            summary: {...}}`` — violations sorted worst-first by how far they
            undercut the limit.
        """
        pcb_path = to_local_path(pcb_path)
        if not Path(pcb_path).exists():
            return {"success": False, "error": f"PCB file not found: {pcb_path}"}
        if fab not in list_fabs():
            return {"success": False,
                    "error": f"Unbekannter Fab '{fab}'. Verfuegbar: {list_fabs()}"}

        from kicad_mcp.tools.pcb_tools import extract_board

        try:
            data = await asyncio.to_thread(extract_board, pcb_path)
            text = await asyncio.to_thread(
                lambda: Path(pcb_path).read_text(encoding="utf-8", errors="replace")
            )
        except Exception as exc:  # pragma: no cover - I/O-Rand
            logger.warning("Board konnte nicht gelesen werden: %s", exc)
            return {"success": False, "error": f"Board konnte nicht gelesen werden: {exc}"}

        stackup = parse_stackup(text)
        thickness = stackup["total_thickness_mm"] if stackup["source"] == "stackup" else 0.0
        result = audit_board(
            data.get("tracks") or [], data.get("vias") or [],
            _net_name_map(data), fab, thickness,
        )
        result["success"] = True
        result["pcb_path"] = pcb_path
        result["stackup_source"] = stackup["source"]
        if not thickness:
            result.setdefault("fab_notes", []).append(
                "Platinendicke nicht geprueft — kein konfigurierter Lagenaufbau im Board."
            )
        return result

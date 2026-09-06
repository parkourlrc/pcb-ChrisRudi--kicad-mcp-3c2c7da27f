# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/tools/distributor_tools.py — Teilesuche und Datenblatt-Beschaffung.

Zweck:  Distributor-Abfragen als MCP-Tools, und der Schritt, der die Luecke von
        ``list_missing_datasheets`` schliesst: die fehlenden PDFs tatsaechlich holen.
Inputs: Suchbegriff bzw. Projektpfad; Zugangsdaten aus der Umgebung
Outputs: Dicts mit ``success``; heruntergeladene Datenblaetter unter ``docs/``
Deps:   utils/distributors, tools/review_tools (Bauteil-Ermittlung)

Scharfschaltung: LCSC arbeitet ohne Zugangsdaten. DigiKey, Mouser und element14
werden erst aktiv, wenn ihr Schluessel im Einrichtungs-Fenster des KiCad-Plugins
hinterlegt (oder als Umgebungsvariable gesetzt) ist. Ein nicht scharfer
Distributor wird als Fehler gemeldet und NICHT durch einen anderen ersetzt —
sonst laesst sich eine Zahl im Bericht ihrer Quelle nicht mehr zuordnen.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastmcp import FastMCP
from mcp.server.fastmcp import Context

from kicad_mcp.utils import distributors as dist
from kicad_mcp.utils.path_env import to_local_path
from kicad_mcp.utils.schematic_parse import extract_components, parse_schematic

logger = logging.getLogger(__name__)

# Nur diese Referenz-Praefixe bekommen ein Datenblatt — Widerstaende und
# Kondensatoren haben keins, das eine Pruefung tragen wuerde.
_IC_PREFIXES = ("U", "Q", "D", "Y", "L")


def _ic_values(sch_path: str) -> dict[str, dict[str, Any]]:
    """Bauteilwerte mit Datenblatt-Bedarf, gruppiert.

    Nutzt denselben geteilten Schaltplan-Parser wie ``list_missing_datasheets``
    (``utils/schematic_parse``), damit beide dieselben Bauteile sehen — eine
    Ermittlung, nicht zwei. Datenblatt-Property nur mit
    ``include_properties=True`` sichtbar.
    """
    tree = parse_schematic(sch_path)
    groups: dict[str, dict[str, Any]] = {}
    for comp in extract_components(tree, include_properties=True):
        ref = (comp.get("reference") or "").upper()
        if not ref.startswith(_IC_PREFIXES):
            continue
        value = (comp.get("value") or "").strip()
        if not value:
            continue
        slot = groups.setdefault(value, {"value": value, "refs": [], "datasheet_url": ""})
        slot["refs"].append(comp.get("reference"))
        url = (comp.get("properties") or {}).get("Datasheet", "") or ""
        if url.startswith("http") and not slot["datasheet_url"]:
            slot["datasheet_url"] = url
    for info in groups.values():
        info["refs"] = sorted(info["refs"])
    return groups


def register_distributor_tools(mcp: FastMCP) -> None:
    """Register the distributor search / datasheet tools."""

    @mcp.tool()
    async def distributor_status(ctx: Context | None = None) -> dict[str, Any]:
        """Report which component distributors are armed and what is missing to arm the rest.

        Use this first whenever a part search, price, stock or datasheet lookup is
        wanted, and whenever one of those fails — it tells you which sources are
        actually available in this installation instead of guessing. Also use it when
        the user asks "why can't you find that part" or "do I need an account".

        LCSC works with no credentials at all. DigiKey, Mouser and element14 each need
        their own free key, entered in the KiCad plugin under Einrichtung >
        Einstellungen or set as an environment variable. Nothing silently falls back
        to a different distributor, so a figure in a report can always be traced to
        the source it came from.

        Args:
            ctx: MCP context.

        Returns:
            ``{success, armed: [...], distributors: {key: {display, role, armed,
            needs_credentials, missing_env, note}}, hint}``.
        """
        state = dist.status()
        return {
            "success": True,
            "armed": dist.armed(),
            "distributors": state,
            "hint": dist.SETTINGS_HINT,
        }

    @mcp.tool()
    async def search_parts(
        query: str,
        distributor: str = "auto",
        limit: int = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Search a component distributor for parts, stock, price and datasheet URLs.

        Use this when the user asks what a part costs, whether it is in stock, for a
        pin-compatible alternative, or for the datasheet of a specific manufacturer
        part number. Prefer this over a web search: the answer comes from the
        distributor's own catalogue with an order number attached, and the datasheet
        URL it returns is the one that belongs to that exact part variant.

        ``distributor="auto"`` picks the first armed source, LCSC first because it
        needs no credentials. Naming a distributor that is not armed returns a clear
        error rather than quietly answering from a different one. Check
        ``distributor_status`` when unsure what is available.

        Args:
            query: Manufacturer part number or keyword. Mouser matches on part
                number, the others also on keywords.
            distributor: ``auto``, ``lcsc``, ``digikey``, ``mouser`` or ``element14``.
            limit: Maximum results (default 10).
            ctx: MCP context.

        Returns:
            ``{success, distributor, query, count, results: [{distributor,
            part_number, mpn, manufacturer, description, datasheet_url, stock,
            unit_price, currency, product_url}, …]}``.
        """
        if not (query or "").strip():
            return {"success": False, "error": "query darf nicht leer sein"}
        try:
            payload = await asyncio.to_thread(
                dist.search, query.strip(), distributor, max(1, int(limit))
            )
        except dist.DistributorError as exc:
            return {"success": False, "error": str(exc)}
        payload["success"] = True
        return payload

    @mcp.tool()
    async def sync_datasheets(
        project_path: str,
        distributor: str = "auto",
        dry_run: bool = True,
        limit: int = 25,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Download the missing datasheets for a project's ICs into its docs/ folder.

        Use this after ``list_missing_datasheets`` reports gaps, and before any review
        that should carry datasheet-backed evidence. Without the PDFs on disk, every
        pin-level and electrical finding is a consistency check only — it must not be
        reported as verified. This tool closes exactly that gap: it collects the IC
        values from the schematic, takes the datasheet URL from the symbol when the
        symbol carries one, looks the rest up at a distributor, and saves each PDF as
        ``<project>/docs/<Value>.pdf`` where the review tools expect it.

        Defaults to a dry run that lists what it would fetch — nothing is written
        until ``dry_run=False``. Files that already exist are never re-downloaded.

        Args:
            project_path: ``.kicad_pro`` file (WSL or Windows path).
            distributor: ``auto``, ``lcsc``, ``digikey``, ``mouser`` or ``element14``.
            dry_run: When True (default) only report the plan.
            limit: Maximum number of datasheets to handle in one call.
            ctx: MCP context.

        Returns:
            ``{success, project_path, docs_dir, dry_run, planned: [...], fetched:
            [...], failed: [...], already_present: [...], summary: {...}}``. Each
            entry names the value, the referencing designators and the source the URL
            came from (``symbol`` or the distributor key).
        """
        project_path = to_local_path(project_path)
        if not os.path.isfile(project_path):
            return {"success": False, "error": f"Project not found: {project_path}"}

        from kicad_mcp.utils.file_utils import get_project_files

        try:
            files = get_project_files(project_path)
        except Exception as exc:
            return {"success": False, "error": f"Cannot resolve project files: {exc}"}
        sch_path = files.get("schematic", "")
        if not sch_path or not os.path.isfile(sch_path):
            return {"success": False, "error": "Schematic not found in project."}

        docs_dir = os.path.join(os.path.dirname(project_path), "docs")
        try:
            groups = await asyncio.to_thread(_ic_values, sch_path)
        except Exception as exc:
            return {"success": False, "error": f"Cannot parse schematic: {exc}"}

        planned: list[dict] = []
        present: list[dict] = []
        for value, info in sorted(groups.items()):
            dest = os.path.join(docs_dir, f"{value}.pdf")
            if os.path.isfile(dest) and os.path.getsize(dest) > 0:
                present.append({"value": value, "path": dest, "refs": info["refs"]})
                continue
            planned.append({"value": value, "refs": info["refs"], "dest": dest,
                            "url": info["datasheet_url"],
                            "url_source": "symbol" if info["datasheet_url"] else ""})
        planned = planned[: max(0, int(limit))]

        # URLs, die das Symbol nicht mitbringt, beim Distributor nachschlagen.
        lookup_errors: list[dict] = []
        for entry in planned:
            if entry["url"]:
                continue
            try:
                found = await asyncio.to_thread(dist.search, entry["value"], distributor, 1)
            except dist.DistributorError as exc:
                lookup_errors.append({"value": entry["value"], "error": str(exc)})
                continue
            hit = (found.get("results") or [{}])[0]
            entry["url"] = hit.get("datasheet_url", "")
            entry["url_source"] = found.get("distributor", "") if entry["url"] else ""
            entry["mpn"] = hit.get("mpn", "")

        if dry_run:
            return {
                "success": True, "project_path": project_path, "docs_dir": docs_dir,
                "dry_run": True, "planned": planned, "already_present": present,
                "failed": lookup_errors,
                "summary": {"to_fetch": sum(1 for p in planned if p["url"]),
                            "without_url": sum(1 for p in planned if not p["url"]),
                            "already_present": len(present)},
                "hint": "Mit dry_run=False tatsaechlich herunterladen.",
            }

        fetched: list[dict] = []
        failed: list[dict] = list(lookup_errors)
        for entry in planned:
            if not entry["url"]:
                failed.append({"value": entry["value"],
                               "error": "Keine Datenblatt-URL gefunden"})
                continue
            try:
                res = await asyncio.to_thread(dist.download, entry["url"], entry["dest"])
                fetched.append({"value": entry["value"], "url_source": entry["url_source"],
                                **res})
            except dist.DistributorError as exc:
                failed.append({"value": entry["value"], "url": entry["url"],
                               "error": str(exc)})
        return {
            "success": True, "project_path": project_path, "docs_dir": docs_dir,
            "dry_run": False, "fetched": fetched, "failed": failed,
            "already_present": present,
            "summary": {"fetched": sum(1 for f in fetched if f.get("downloaded")),
                        "failed": len(failed), "already_present": len(present)},
        }

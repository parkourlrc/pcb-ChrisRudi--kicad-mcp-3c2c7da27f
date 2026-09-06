# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/mcp_compat.py — ein Tool aufrufen, egal welche fastmcp-Generation.

Zweck:  In-Process-Aufruf und Auflistung der eigenen MCP-Tools, unabhaengig davon,
        ob die installierte fastmcp-Version die Methoden oeffentlich oder privat fuehrt.
Inputs: FastMCP-Server-Instanz, Toolname, Argument-Dict
Outputs: Ergebnis als Dict; Tool-Liste
Deps:   stdlib (asyncio). Kein Import von fastmcp — nur Duck-Typing.

Hintergrund: ``FastMCP.call_tool`` und ``FastMCP.list_tools`` wurden in fastmcp 2.11
zu ``_call_tool`` / ``_list_tools``. Selftest, Demo und die Circuit-Block-Helfer
riefen weiter die oeffentlichen Namen — auf jedem frisch aufgesetzten Rechner
(Linux, Windows, VM) loesen die Abhaengigkeiten auf die neue Version auf, und
``python -m kicad_mcp.selftest`` sowie der Demo-Ablauf brachen mit
``AttributeError``. Drei Kopien derselben Aufrufzeile hiessen drei Baustellen;
diese eine Stelle ersetzt sie.

Zwei Wege, in dieser Reihenfolge:

1. **fastmcp-eigener In-Memory-Client** — der von fastmcp vorgesehene Weg fuer
   In-Process-Aufrufe. Er baut den Request-Kontext auf, den Tools mit einem
   ``ctx``-Parameter brauchen; ohne ihn scheitert ein Direktaufruf mit
   ``RuntimeError: No active context found``.
2. **Direkter Methodenaufruf** — fuer die SDK-eigene ``mcp.server.fastmcp``-
   Variante (die Tests nutzen sie) und fuer aeltere fastmcp-Staende.

Bewusst ohne Versions-Abfrage: was existiert, entscheidet ``getattr`` bzw. der
Import-Versuch. Das ueberlebt auch die naechste Umbenennung, ohne eine
Versionstabelle zu pflegen.
"""

from __future__ import annotations

import asyncio
from typing import Any

# Bevorzugt der oeffentliche Name, dann der private. Reihenfolge = Praeferenz.
_CALL_NAMES = ("call_tool", "_call_tool")
_LIST_NAMES = ("list_tools", "_list_tools")


def _fastmcp_client(server: Any):
    """Den In-Memory-Client zurueckgeben, wenn ``server`` ein fastmcp-Server ist.

    ``None`` heisst: kein fastmcp-Server (oder fastmcp fehlt) — dann traegt der
    Direktaufruf.
    """
    try:
        import fastmcp  # lokal: kicad_mcp/utils/ soll ohne fastmcp importierbar bleiben
    except ImportError:
        return None
    if not isinstance(server, fastmcp.FastMCP):
        return None
    return fastmcp.Client(server)


def _bind(server: Any, names: tuple[str, ...]) -> Any:
    for name in names:
        fn = getattr(server, name, None)
        if callable(fn):
            return fn
    raise AttributeError(
        f"Dieser MCP-Server kennt keine von {names}. Die installierte "
        "fastmcp-Version hat die API erneut umbenannt — den Namen in "
        "kicad_mcp/utils/mcp_compat.py ergaenzen."
    )


def result_dict(result: Any) -> dict:
    """Tool-Ergebnis auf ein Dict normalisieren.

    Moderne Versionen liefern ein ``ToolResult`` / ``CallToolResult`` mit
    ``structured_content``; faellt das weg, kommt das Rohergebnis unter ``raw``
    zurueck, damit der Aufrufer nie ``None`` auspacken muss.
    """
    if isinstance(result, dict):
        return result
    data = getattr(result, "structured_content", None)
    if not isinstance(data, dict):
        data = getattr(result, "data", None)
    return data if isinstance(data, dict) else {"raw": result}


async def call_tool(server: Any, name: str, arguments: dict) -> Any:
    """Ein Tool aufrufen und das Rohergebnis zurueckgeben."""
    client = _fastmcp_client(server)
    if client is not None:
        async with client:
            return await client.call_tool(name, arguments)
    return await _bind(server, _CALL_NAMES)(name, arguments)


async def list_tools(server: Any) -> list:
    """Die registrierten Tools auflisten."""
    client = _fastmcp_client(server)
    if client is not None:
        async with client:
            return list(await client.list_tools())
    return list(await _bind(server, _LIST_NAMES)())


def call_tool_sync(server: Any, name: str, arguments: dict) -> dict:
    """Synchroner Aufruf mit normalisiertem Dict — der uebliche Weg.

    Nicht aus einem laufenden Event-Loop heraus aufrufen; dort gilt ``call_tool``
    (siehe ``tools/circuit_block_tools_helpers.py`` fuer den Worker-Thread-Fall).
    """
    return result_dict(asyncio.run(call_tool(server, name, arguments)))


def list_tools_sync(server: Any) -> list:
    """Synchrone Tool-Liste."""
    return asyncio.run(list_tools(server))

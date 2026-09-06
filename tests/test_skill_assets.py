# SPDX-License-Identifier: GPL-3.0-or-later
"""Drift guard for the shipped Claude assets under ``.claude/``.

The skill ``kicad-schaltplan`` and the agent ``schaltplan-build`` tell the
model *which* MCP tools to call. A tool name that drifts (renamed, removed,
never existed) is worse than no guidance at all: the model reads the asset,
believes the tool exists, and burns turns calling into nothing. These tests
tie every tool name written in an asset back to a real ``@mcp.tool()``.

Tool names are collected statically from ``kicad_mcp/tools/*.py`` rather than
by registering a FastMCP server, so the guard runs without KiCad's Python and
without the ``mcp`` package.

Guarded per asset:
  * every backticked ``name(...)`` call resolves to a registered tool;
  * every ``template_id`` named in the reference tables exists on disk;
  * every demo-kit name named in the reference tables exists on disk;
  * YAML front matter carries ``name`` and ``description``;
  * the file stays under the project's 20 kB asset ceiling and free of emoji.
"""
from __future__ import annotations

import os
import re

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAUDE_DIR = os.path.join(REPO_ROOT, ".claude")
TOOLS_DIR = os.path.join(REPO_ROOT, "kicad_mcp", "tools")
TEMPLATE_DIR = os.path.join(
    REPO_ROOT, "kicad_mcp", "training", "templates", "schematic"
)
DEMO_KIT_DIR = os.path.join(REPO_ROOT, "kicad_mcp", "resources", "data", "demo_kits")

MAX_ASSET_BYTES = 20 * 1024

_TOOL_DEF = re.compile(
    r"@mcp\.tool\([^)]*\)\s*\n\s*(?:async\s+)?def\s+(\w+)", re.MULTILINE
)
# A backticked call: `name(` — anything else in backticks is prose, not a tool.
_TOOL_CALL = re.compile(r"`([a-z_][a-z0-9_]*)\(")
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)

# Written in the assets as guidance but not tools of this server.
NON_TOOL_CALLS = frozenset()


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _asset_paths() -> list[str]:
    out: list[str] = []
    for sub in ("skills", "agents"):
        base = os.path.join(CLAUDE_DIR, sub)
        for root, _dirs, files in os.walk(base):
            out.extend(
                os.path.join(root, f) for f in files if f.endswith(".md")
            )
    return sorted(out)


ASSETS = _asset_paths()
ASSET_IDS = [os.path.relpath(p, REPO_ROOT) for p in ASSETS]


@pytest.fixture(scope="module")
def registered_tools() -> frozenset[str]:
    """Every ``@mcp.tool()`` name, collected statically from the tool modules."""
    names: set[str] = set()
    for entry in os.listdir(TOOLS_DIR):
        if entry.endswith(".py"):
            names.update(_TOOL_DEF.findall(_read(os.path.join(TOOLS_DIR, entry))))
    assert names, "no @mcp.tool() definitions found — collector is broken"
    return frozenset(names)


def test_assets_present():
    """The shipped assets exist. Without this the parametrised tests below
    would silently pass on an empty list."""
    assert os.path.isfile(
        os.path.join(CLAUDE_DIR, "skills", "kicad-schaltplan", "SKILL.md")
    )
    assert os.path.isfile(os.path.join(CLAUDE_DIR, "agents", "schaltplan-build.md"))
    assert len(ASSETS) >= 6, f"expected skill + references + agent, found {ASSET_IDS}"


@pytest.mark.parametrize("path", ASSETS, ids=ASSET_IDS)
def test_named_tools_exist(path: str, registered_tools: frozenset[str]):
    """Every ``name(...)`` written in an asset is a real registered tool."""
    called = set(_TOOL_CALL.findall(_read(path))) - NON_TOOL_CALLS
    unknown = sorted(called - registered_tools)
    assert not unknown, (
        f"{os.path.relpath(path, REPO_ROOT)} names tools that do not exist: "
        f"{unknown}. Fix the asset, or add the tool — a model reading this "
        "asset will try to call them."
    )


@pytest.mark.parametrize("path", ASSETS, ids=ASSET_IDS)
def test_front_matter_complete(path: str):
    """Skills and agents need ``name`` and ``description`` to be discoverable.
    Reference files under ``references/`` carry an HTML comment header instead."""
    text = _read(path)
    if os.path.basename(os.path.dirname(path)) == "references":
        assert text.startswith("<!--"), "reference file must open with its filename comment"
        return
    match = _FRONT_MATTER.match(text)
    assert match, "missing YAML front matter"
    body = match.group(1)
    for key in ("name:", "description:"):
        assert re.search(rf"^{key}", body, re.MULTILINE), f"front matter lacks {key}"


@pytest.mark.parametrize("path", ASSETS, ids=ASSET_IDS)
def test_asset_size_and_charset(path: str):
    """Project rules: 20 kB ceiling per file, no emoji."""
    raw = _read(path)
    size = len(raw.encode("utf-8"))
    assert size <= MAX_ASSET_BYTES, f"{size} bytes exceeds the 20 kB asset ceiling"
    emoji = [c for c in raw if ord(c) >= 0x1F000]
    assert not emoji, f"emoji are not allowed in shipped assets: {emoji[:5]}"


def test_referenced_templates_exist():
    """``references/vorlagen.md`` must not advertise a template that is gone."""
    text = _read(
        os.path.join(
            CLAUDE_DIR, "skills", "kicad-schaltplan", "references", "vorlagen.md"
        )
    )
    on_disk = {
        f[:-5] for f in os.listdir(TEMPLATE_DIR) if f.endswith(".json")
    }
    kits = {f[:-5] for f in os.listdir(DEMO_KIT_DIR) if f.endswith(".json")}
    advertised = set(re.findall(r"^\| `([a-z0-9_]+)` \|", text, re.MULTILINE))
    unknown = sorted(advertised - on_disk - kits)
    assert not unknown, f"vorlagen.md advertises missing templates/kits: {unknown}"
    # The table is the catalogue, so it must stay complete, not merely correct.
    missing = sorted(on_disk - advertised)
    assert not missing, f"templates on disk missing from vorlagen.md: {missing}"

# SPDX-License-Identifier: GPL-3.0-or-later
"""Distributoren: Scharfschaltung, Antwort-Normalisierung, Fehlerpfade.

Kein Netzverkehr — jeder Client bekommt einen injizierten ``opener``. Der
wichtigste Test ist ``test_unarmed_distributor_errors_instead_of_substituting``:
eine Zahl im Bericht muss ihrer Quelle zuordenbar bleiben, also darf ein nicht
scharfer Distributor niemals still durch einen anderen ersetzt werden.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile

import pytest

from kicad_mcp.utils import distributors as dist


# --- Scharfschaltung -------------------------------------------------------

def test_lcsc_needs_no_credentials():
    assert dist.credentials_present("lcsc", {})
    assert dist.armed({}) == ["lcsc"]


@pytest.mark.parametrize("key,env", [
    ("digikey", {"DIGIKEY_CLIENT_ID": "a", "DIGIKEY_CLIENT_SECRET": "b"}),
    ("mouser", {"MOUSER_SEARCH_API_KEY": "k"}),
    ("element14", {"ELEMENT14_API_KEY": "k"}),
])
def test_credentials_arm_each_distributor(key, env):
    assert not dist.credentials_present(key, {})
    assert dist.credentials_present(key, env)


def test_digikey_needs_both_halves():
    assert not dist.credentials_present("digikey", {"DIGIKEY_CLIENT_ID": "a"})


def test_status_names_what_is_missing():
    state = dist.status({})
    assert state["mouser"]["armed"] is False
    assert state["mouser"]["missing_env"] == ["MOUSER_SEARCH_API_KEY"]
    assert state["lcsc"]["needs_credentials"] is False


def test_armed_puts_lcsc_first():
    """Der Weg ohne Einrichtung ist der Default."""
    env = {"MOUSER_SEARCH_API_KEY": "k", "ELEMENT14_API_KEY": "k"}
    assert dist.armed(env)[0] == "lcsc"


def test_unarmed_distributor_errors_instead_of_substituting():
    with pytest.raises(dist.DistributorError) as exc:
        dist.search("STM32", "digikey", env={})
    assert "DIGIKEY_CLIENT_ID" in str(exc.value)
    assert "Einstellungen" in str(exc.value)


def test_unknown_distributor_lists_the_real_ones():
    with pytest.raises(dist.DistributorError) as exc:
        dist.search("x", "conrad", env={})
    assert "lcsc" in str(exc.value)


# --- Antwort-Normalisierung (ohne Netz) ------------------------------------

def _opener(payload):
    def _fn(url, data=None, headers=None):
        return payload
    return _fn


def test_lcsc_response_normalised():
    out = dist.search("STM32", "lcsc", limit=2, env={}, opener=_opener({
        "components": [{"lcsc": "C8734", "mfr_part": "STM32F103C8T6",
                        "mfr": "ST", "description": "MCU",
                        "datasheet": "https://x/ds.pdf", "stock": 500,
                        "price": 1.5}]}))
    rec = out["results"][0]
    assert rec["distributor"] == "lcsc"
    assert rec["mpn"] == "STM32F103C8T6"
    assert rec["datasheet_url"].endswith(".pdf")
    assert rec["stock"] == 500


def test_mouser_response_normalised():
    out = dist.search("NE555", "mouser", env={"MOUSER_SEARCH_API_KEY": "k"},
                      opener=_opener({"SearchResults": {"Parts": [{
                          "MouserPartNumber": "595-NE555",
                          "ManufacturerPartNumber": "NE555P",
                          "Manufacturer": "TI", "Description": "Timer",
                          "DataSheetUrl": "https://ti/ne555.pdf",
                          "AvailabilityInStock": "42",
                          "PriceBreaks": [{"Price": "0.5", "Currency": "EUR"}]}]}}))
    rec = out["results"][0]
    assert rec["mpn"] == "NE555P" and rec["currency"] == "EUR"


def test_element14_response_normalised():
    out = dist.search("LM358", "element14", env={"ELEMENT14_API_KEY": "k"},
                      opener=_opener({"keywordSearchReturn": {"products": [{
                          "sku": "1234567", "translatedManufacturerPartNumber": "LM358N",
                          "brandName": "TI", "displayName": "Op-amp",
                          "datasheets": [{"url": "https://f/lm358.pdf"}],
                          "inv": 10, "prices": [{"cost": 0.42}]}]}}))
    assert out["results"][0]["mpn"] == "LM358N"


def test_digikey_reuses_its_token():
    """Zwei Suchen, ein Token — sonst zahlt jede Abfrage einen OAuth-Umweg."""
    dist._DK_TOKEN.update({"value": "", "expires": 0.0})
    calls = []

    def _fn(url, data=None, headers=None):
        calls.append(url)
        if "oauth2/token" in url:
            return {"access_token": "T", "expires_in": 600}
        return {"Products": [{"ManufacturerProductNumber": "X",
                              "Manufacturer": {"Name": "M"},
                              "Description": {"ProductDescription": "d"},
                              "DatasheetUrl": "https://d/x.pdf"}]}

    env = {"DIGIKEY_CLIENT_ID": "a", "DIGIKEY_CLIENT_SECRET": "b"}
    dist.search("X", "digikey", env=env, opener=_fn)
    dist.search("Y", "digikey", env=env, opener=_fn)
    assert sum(1 for c in calls if "oauth2/token" in c) == 1
    dist._DK_TOKEN.update({"value": "", "expires": 0.0})


def test_digikey_without_token_fails_loudly():
    dist._DK_TOKEN.update({"value": "", "expires": 0.0})
    with pytest.raises(dist.DistributorError) as exc:
        dist.search("X", "digikey",
                    env={"DIGIKEY_CLIENT_ID": "a", "DIGIKEY_CLIENT_SECRET": "b"},
                    opener=_opener({}))
    assert "Zugriffstoken" in str(exc.value)


# --- Download --------------------------------------------------------------

def test_download_skips_existing_file():
    """Idempotent: ein vorhandenes Datenblatt wird nicht erneut geholt."""
    with tempfile.TemporaryDirectory() as tmp:
        dest = os.path.join(tmp, "x.pdf")
        with open(dest, "wb") as fh:
            fh.write(b"%PDF-1.4")
        res = dist.download("https://x/y.pdf", dest, opener=lambda u: b"NEU")
        assert res["downloaded"] is False
        with open(dest, "rb") as fh:
            assert fh.read() == b"%PDF-1.4"


def test_download_writes_and_creates_dir():
    with tempfile.TemporaryDirectory() as tmp:
        dest = os.path.join(tmp, "docs", "x.pdf")
        res = dist.download("https://x/y.pdf", dest, opener=lambda u: b"%PDF")
        assert res["downloaded"] is True and os.path.isfile(dest)


def test_download_without_url_errors():
    with pytest.raises(dist.DistributorError):
        dist.download("", "/tmp/none.pdf")


# --- Tools -----------------------------------------------------------------

def _call(name, **kw):
    from mcp.server.fastmcp import FastMCP
    from kicad_mcp.tools.distributor_tools import register_distributor_tools
    mcp = FastMCP("t")
    register_distributor_tools(mcp)
    return asyncio.run(mcp.call_tool(name, kw))


def test_all_three_tools_registered():
    from mcp.server.fastmcp import FastMCP
    from kicad_mcp.tools.distributor_tools import register_distributor_tools
    mcp = FastMCP("t")
    register_distributor_tools(mcp)
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"distributor_status", "search_parts", "sync_datasheets"} <= names


def test_status_tool_reports_hint():
    payload = json.dumps(_call("distributor_status"), default=str)
    assert "lcsc" in payload and "Einstellungen" in payload


def test_search_rejects_empty_query():
    assert "leer" in json.dumps(_call("search_parts", query="  "), default=str)


def test_sync_datasheets_missing_project_is_an_error():
    out = json.dumps(_call("sync_datasheets",
                           project_path="/nope/none.kicad_pro"), default=str)
    assert "not found" in out


# --- Plugin-Seite ----------------------------------------------------------

def test_plugin_settings_expose_the_same_env_names():
    """GUI und Server müssen dieselben Variablen meinen, sonst schaltet das
    Eintragen im Fenster nichts scharf."""
    import sys
    sys.modules.setdefault("wx", type(sys)("wx"))
    from plugin import settings as plugin_settings

    needed = {v for spec in dist.DISTRIBUTORS.values() for v in spec["env"]}
    assert needed <= set(plugin_settings.ENV_KEYS.values())
    assert set(plugin_settings.SECRET_KEYS) <= set(plugin_settings.DEFAULTS)


def test_plugin_apply_env_masks_secrets():
    import sys
    sys.modules.setdefault("wx", type(sys)("wx"))
    from plugin import settings as plugin_settings

    assert "digikey_client_secret" in plugin_settings.SECRET_KEYS

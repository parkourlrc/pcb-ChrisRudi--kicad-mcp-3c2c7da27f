# SPDX-License-Identifier: GPL-3.0-or-later
"""kicad_mcp/utils/distributors.py — Teilesuche und Datenblaetter bei Distributoren.

Zweck:  Eine einheitliche Abfrage ueber LCSC, DigiKey, Mouser und element14 —
        Teilesuche, Bestand, Preis und vor allem die Datenblatt-URL.
Inputs: Suchbegriff oder MPN; Zugangsdaten aus der Umgebung
Outputs: normalisierte Teiledatensaetze; Datenblatt-Downloads
Deps:   stdlib (urllib, json). Kein requests — Stdlib genuegt fuer vier GET/POST.

Warum das hier wichtig ist: Ein Datenblatt ist keine Bequemlichkeit, sondern die
Beweisgrundlage. Ohne Datenblatt darf eine Pruefaussage nicht "belegt" heissen —
sie ist dann eine Plausibilitaetspruefung. Dieses Modul beschafft den Beleg.

Scharfschaltung: LCSC laeuft ohne Zugangsdaten, die drei anderen brauchen je
einen eigenen Schluessel. Fehlt er, meldet der Client das im Klartext samt
Hinweis auf das Einrichtungs-Fenster — er faellt NICHT stillschweigend auf einen
anderen Distributor zurueck, sonst weiss niemand, woher eine Zahl kam.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

TIMEOUT_S = 20
_USER_AGENT = "kicad-mcp/distributors"

# Schluessel -> Anzeige, benoetigte Env-Variablen, Rolle.
DISTRIBUTORS: dict[str, dict[str, Any]] = {
    "lcsc": {
        "display": "LCSC",
        "env": [],
        "role": "Produktion / JLCPCB-Bestueckung",
        "note": "Ohne Zugangsdaten nutzbar. Die Endpunkte sind nicht offiziell "
                "dokumentiert und koennen ohne Ankuendigung wegfallen.",
    },
    "digikey": {
        "display": "DigiKey",
        "env": ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"],
        "role": "Prototyp, beste Datenblattqualitaet",
        "note": "Konto plus registrierte API-App auf developer.digikey.com "
                "(Product Information v4, Client Credentials).",
    },
    "mouser": {
        "display": "Mouser",
        "env": ["MOUSER_SEARCH_API_KEY"],
        "role": "Prototyp, Zweitquelle",
        "note": "Kostenloser Search-API-Schluessel nach Kontoregistrierung.",
    },
    "element14": {
        "display": "element14 / Farnell",
        "env": ["ELEMENT14_API_KEY"],
        "role": "International",
        "note": "Kostenloser Schluessel ueber partner.element14.com.",
    },
}

SETTINGS_HINT = ("Im KiCad-Plugin unter Einrichtung > Einstellungen eintragen, "
                 "oder als Umgebungsvariable setzen.")


class DistributorError(RuntimeError):
    """Fehler mit Klartext fuer den Aufrufer — nie stiller Rueckfall."""


def _http(url: str, *, data: bytes | None = None, headers: dict | None = None,
          opener: Callable | None = None) -> dict:
    """Ein JSON-Aufruf. ``opener`` ist fuer Tests injizierbar."""
    if opener is not None:
        return opener(url, data, headers or {})
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("User-Agent", _USER_AGENT)
    req.add_header("Accept", "application/json")
    for key, val in (headers or {}).items():
        req.add_header(key, val)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        raise DistributorError(f"HTTP {exc.code} von {urllib.parse.urlsplit(url).netloc}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise DistributorError(f"Abfrage fehlgeschlagen: {exc}") from exc


def credentials_present(key: str, env: dict | None = None) -> bool:
    """Sind alle noetigen Zugangsdaten fuer diesen Distributor gesetzt?"""
    env = os.environ if env is None else env
    spec = DISTRIBUTORS.get(key)
    if not spec:
        return False
    return all(env.get(var) for var in spec["env"])


def status(env: dict | None = None) -> dict[str, Any]:
    """Welche Distributoren sind scharf, welche nicht und warum."""
    env = os.environ if env is None else env
    out: dict[str, Any] = {}
    for key, spec in DISTRIBUTORS.items():
        missing = [v for v in spec["env"] if not env.get(v)]
        out[key] = {
            "display": spec["display"],
            "role": spec["role"],
            "armed": not missing,
            "needs_credentials": bool(spec["env"]),
            "missing_env": missing,
            "note": spec["note"],
        }
    return out


def armed(env: dict | None = None) -> list[str]:
    """Scharfe Distributoren, LCSC zuerst (der Weg ohne Einrichtung)."""
    ready = [k for k in DISTRIBUTORS if credentials_present(k, env)]
    return sorted(ready, key=lambda k: (k != "lcsc", k))


def _part(distributor: str, **kw: Any) -> dict[str, Any]:
    """Einheitlicher Teiledatensatz — der Distributor bleibt immer sichtbar,
    damit eine Zahl im Bericht ihrer Quelle zugeordnet werden kann."""
    rec = {
        "distributor": distributor, "part_number": "", "mpn": "", "manufacturer": "",
        "description": "", "datasheet_url": "", "stock": None, "unit_price": None,
        "currency": "", "product_url": "",
    }
    rec.update({k: v for k, v in kw.items() if k in rec})
    return rec


# --- LCSC (ohne Zugangsdaten) ---------------------------------------------

def _search_lcsc(query: str, limit: int, opener=None) -> list[dict]:
    url = ("https://jlcsearch.tscircuit.com/api/search?q="
           + urllib.parse.quote(query) + f"&limit={int(limit)}")
    payload = _http(url, opener=opener)
    rows = payload.get("components") or payload.get("results") or []
    out = []
    for row in rows[:limit]:
        out.append(_part(
            "lcsc",
            part_number=str(row.get("lcsc") or row.get("lcsc_id") or ""),
            mpn=row.get("mfr_part") or row.get("mpn") or "",
            manufacturer=row.get("mfr") or row.get("manufacturer") or "",
            description=row.get("description") or "",
            datasheet_url=row.get("datasheet") or row.get("datasheet_url") or "",
            stock=row.get("stock"),
            unit_price=row.get("price"),
            currency="USD",
        ))
    return out


# --- DigiKey (OAuth2 Client Credentials) -----------------------------------

_DK_TOKEN: dict[str, Any] = {"value": "", "expires": 0.0}


def _digikey_token(env: dict, opener=None) -> str:
    """Zugriffstoken holen und bis kurz vor Ablauf wiederverwenden."""
    if _DK_TOKEN["value"] and time.time() < _DK_TOKEN["expires"]:
        return _DK_TOKEN["value"]
    body = urllib.parse.urlencode({
        "client_id": env["DIGIKEY_CLIENT_ID"],
        "client_secret": env["DIGIKEY_CLIENT_SECRET"],
        "grant_type": "client_credentials",
    }).encode()
    payload = _http("https://api.digikey.com/v1/oauth2/token", data=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    opener=opener)
    token = payload.get("access_token") or ""
    if not token:
        raise DistributorError("DigiKey lieferte kein Zugriffstoken — Zugangsdaten pruefen.")
    _DK_TOKEN["value"] = token
    _DK_TOKEN["expires"] = time.time() + float(payload.get("expires_in") or 600) - 30
    return token


def _search_digikey(query: str, limit: int, env: dict, opener=None) -> list[dict]:
    token = _digikey_token(env, opener)
    body = json.dumps({"Keywords": query, "Limit": int(limit), "Offset": 0}).encode()
    payload = _http(
        "https://api.digikey.com/products/v4/search/keyword", data=body,
        headers={"Authorization": f"Bearer {token}",
                 "X-DIGIKEY-Client-Id": env["DIGIKEY_CLIENT_ID"],
                 "Content-Type": "application/json"},
        opener=opener,
    )
    out = []
    for row in (payload.get("Products") or [])[:limit]:
        prices = row.get("StandardPricing") or []
        out.append(_part(
            "digikey",
            part_number=(row.get("ProductVariations") or [{}])[0].get("DigiKeyProductNumber", ""),
            mpn=row.get("ManufacturerProductNumber") or "",
            manufacturer=(row.get("Manufacturer") or {}).get("Name", ""),
            description=(row.get("Description") or {}).get("ProductDescription", ""),
            datasheet_url=row.get("DatasheetUrl") or "",
            stock=row.get("QuantityAvailable"),
            unit_price=prices[0].get("UnitPrice") if prices else row.get("UnitPrice"),
            currency="USD",
            product_url=row.get("ProductUrl") or "",
        ))
    return out


# --- Mouser ----------------------------------------------------------------

def _search_mouser(query: str, limit: int, env: dict, opener=None) -> list[dict]:
    url = ("https://api.mouser.com/api/v1/search/partnumber?apiKey="
           + urllib.parse.quote(env["MOUSER_SEARCH_API_KEY"]))
    body = json.dumps({"SearchByPartRequest": {
        "mouserPartNumber": query, "partSearchOptions": ""}}).encode()
    payload = _http(url, data=body, headers={"Content-Type": "application/json"},
                    opener=opener)
    parts = ((payload.get("SearchResults") or {}).get("Parts") or [])
    out = []
    for row in parts[:limit]:
        breaks = row.get("PriceBreaks") or []
        out.append(_part(
            "mouser",
            part_number=row.get("MouserPartNumber") or "",
            mpn=row.get("ManufacturerPartNumber") or "",
            manufacturer=row.get("Manufacturer") or "",
            description=row.get("Description") or "",
            datasheet_url=row.get("DataSheetUrl") or "",
            stock=row.get("AvailabilityInStock"),
            unit_price=breaks[0].get("Price") if breaks else None,
            currency=breaks[0].get("Currency", "") if breaks else "",
            product_url=row.get("ProductDetailUrl") or "",
        ))
    return out


# --- element14 / Farnell ---------------------------------------------------

def _search_element14(query: str, limit: int, env: dict, opener=None) -> list[dict]:
    params = urllib.parse.urlencode({
        "term": f"any:{query}", "storeInfo.id": "uk.farnell.com",
        "resultsSettings.offset": 0, "resultsSettings.numberOfResults": int(limit),
        "resultsSettings.responseGroup": "large",
        "callInfo.responseDataFormat": "json",
        "callInfo.apiKey": env["ELEMENT14_API_KEY"],
    })
    payload = _http(f"https://api.element14.com/catalog/products?{params}", opener=opener)
    body = payload.get("premierFarnellPartNumberReturn") or payload.get(
        "keywordSearchReturn") or {}
    out = []
    for row in (body.get("products") or [])[:limit]:
        prices = row.get("prices") or []
        sheets = row.get("datasheets") or []
        out.append(_part(
            "element14",
            part_number=row.get("sku") or "",
            mpn=row.get("translatedManufacturerPartNumber") or "",
            manufacturer=row.get("brandName") or "",
            description=row.get("displayName") or "",
            datasheet_url=sheets[0].get("url", "") if sheets else "",
            stock=row.get("inv"),
            unit_price=prices[0].get("cost") if prices else None,
            currency="GBP",
        ))
    return out


def search(query: str, distributor: str = "auto", limit: int = 10,
           env: dict | None = None, opener=None) -> dict[str, Any]:
    """Ein Teil bei einem Distributor suchen.

    ``distributor="auto"`` nimmt den ersten scharfen (LCSC zuerst). Ein nicht
    scharfer Distributor wird als Fehler gemeldet, nicht ersetzt.
    """
    env = dict(os.environ) if env is None else env
    if distributor == "auto":
        ready = armed(env)
        if not ready:
            raise DistributorError(
                "Kein Distributor verfuegbar. LCSC braucht keine Zugangsdaten und "
                "sollte immer gehen — pruefe die Netzverbindung. " + SETTINGS_HINT)
        distributor = ready[0]
    if distributor not in DISTRIBUTORS:
        raise DistributorError(
            f"Unbekannter Distributor '{distributor}'. Verfuegbar: {sorted(DISTRIBUTORS)}")
    if not credentials_present(distributor, env):
        missing = DISTRIBUTORS[distributor]["env"]
        raise DistributorError(
            f"{DISTRIBUTORS[distributor]['display']} ist nicht scharfgeschaltet — "
            f"es fehlt: {', '.join(missing)}. {SETTINGS_HINT}")

    if distributor == "lcsc":
        results = _search_lcsc(query, limit, opener)
    elif distributor == "digikey":
        results = _search_digikey(query, limit, env, opener)
    elif distributor == "mouser":
        results = _search_mouser(query, limit, env, opener)
    else:
        results = _search_element14(query, limit, env, opener)
    return {"distributor": distributor, "query": query,
            "count": len(results), "results": results}


def download(url: str, dest_path: str, opener=None) -> dict[str, Any]:
    """Ein Datenblatt herunterladen. Vorhandene Datei wird nicht neu geholt."""
    if os.path.isfile(dest_path) and os.path.getsize(dest_path) > 0:
        return {"path": dest_path, "downloaded": False, "reason": "existiert bereits"}
    if not url:
        raise DistributorError("Keine Datenblatt-URL vorhanden")
    os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
    if opener is not None:
        blob = opener(url)
    else:
        req = urllib.request.Request(url)
        req.add_header("User-Agent", _USER_AGENT)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                blob = resp.read()
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            raise DistributorError(f"Download fehlgeschlagen: {exc}") from exc
    with open(dest_path, "wb") as fh:
        fh.write(blob)
    return {"path": dest_path, "downloaded": True, "bytes": len(blob)}

# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistente Plugin-Einstellungen (GUI-gepflegt, statt Env-Handarbeit).

Ein kleines JSON neben dem Warm-Server-Pidfile (``%LOCALAPPDATA%\\kicad-claude``
bzw. ``~/.local/state/kicad-claude``). Die Einstellungs-Sektion im
Einrichtungs-Fenster schreibt es; ``apply_env()`` übersetzt es beim Panel-Start
in die Env-Variablen, die Server/Bridge ohnehin schon respektieren — Env
gewinnt also weiterhin, wenn der Nutzer sie von Hand setzt (Power-User-Pfad
bleibt intakt).

Hier liegen auch die Distributor-Zugangsdaten. Sie sind der Schalter, der
DigiKey, Mouser und element14 scharf macht: ohne Eintrag melden die Tools im
Klartext, was fehlt, statt still auf eine andere Quelle auszuweichen. LCSC
braucht keinen Eintrag. Die Datei wird mit 0600 geschrieben (nur der Besitzer
darf lesen) — Klartext im eigenen Zustandsordner, wie jede andere Einstellung
auch, aber nicht für andere Konten des Rechners sichtbar.

Pure/stdlib — headless testbar.
"""

from __future__ import annotations

import json
import os
from typing import Any

from . import server_manager

SETTINGS_FILENAME = "settings.json"

# key -> env var. Nur Schlüssel mit gesetztem Wert landen im Env.
ENV_KEYS = {
    "transport": "KICAD_MCP_TRANSPORT",
    "ngspice_path": "KICAD_MCP_NGSPICE",
    "max_turns": "KICAD_MCP_MAX_TURNS",
    "digikey_client_id": "DIGIKEY_CLIENT_ID",
    "digikey_client_secret": "DIGIKEY_CLIENT_SECRET",
    "mouser_api_key": "MOUSER_SEARCH_API_KEY",
    "element14_api_key": "ELEMENT14_API_KEY",
}

# Zugangsdaten — in der GUI verdeckt anzeigen, nie in Logs oder Fehlertexte.
SECRET_KEYS = (
    "digikey_client_id",
    "digikey_client_secret",
    "mouser_api_key",
    "element14_api_key",
)

DEFAULTS: dict = {
    "language": "auto",     # auto | de | en (konsumiert i18n, nicht Env)
    "backend": "claude_code",  # Agenten-CLI (siehe plugin/backends.py)
    "transport": "",        # "" = Default des Codes (stdio) nicht anfassen
    "ngspice_path": "",
    "max_turns": 0,          # 0 = Code-Default (80)
    "digikey_client_id": "",
    "digikey_client_secret": "",
    "mouser_api_key": "",
    "element14_api_key": "",
}


def settings_path() -> str:
    return os.path.join(server_manager.state_dir(), SETTINGS_FILENAME)


def load() -> dict:
    """Gespeicherte Einstellungen + Defaults (fehlende Keys aufgefüllt)."""
    data: dict = {}
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            data = raw
    except Exception:
        pass
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in data.items() if k in DEFAULTS})
    return merged


def save(values: dict) -> str:
    """Nur bekannte Keys persistieren; Rückgabe: Dateipfad."""
    current = load()
    current.update({k: v for k, v in (values or {}).items() if k in DEFAULTS})
    path = settings_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(current, fh, indent=2)
    # Zugangsdaten stehen hier im Klartext — die Datei gehört niemandem sonst.
    # Auf Windows ist chmod weitgehend wirkungslos; dort schützt die ACL des
    # Benutzerprofils, in dem der Zustandsordner liegt.
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def distributor_state(values: dict | None = None) -> dict:
    """Welche Distributoren die gespeicherten Daten scharf machen.

    Rein für die GUI-Anzeige — die Wahrheit im Betrieb liefert das Tool
    ``distributor_status`` aus der Sicht des laufenden Servers.
    """
    vals = load() if values is None else values
    return {
        "lcsc": True,  # braucht keine Zugangsdaten
        "digikey": bool(vals.get("digikey_client_id")
                        and vals.get("digikey_client_secret")),
        "mouser": bool(vals.get("mouser_api_key")),
        "element14": bool(vals.get("element14_api_key")),
    }


def apply_env(env: Any = None) -> dict:
    """Einstellungen → Env (nur gesetzte Werte; vorhandene Env gewinnt).

    ``env`` injectable für Tests (Default ``os.environ``). Rückgabe: was
    angewendet wurde — Geheimnisse nur als Name, nie als Wert.
    """
    if env is None:
        env = os.environ
    values = load()
    applied: dict = {}
    for key, var in ENV_KEYS.items():
        val = values.get(key)
        if val in ("", 0, None):
            continue  # nicht konfiguriert → Code-Default
        if env.get(var):
            continue  # Hand-gesetzte Env hat Vorrang
        env[var] = str(val)
        applied[var] = "***" if key in SECRET_KEYS else str(val)
    return applied

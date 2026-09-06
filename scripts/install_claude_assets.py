# scripts/install_claude_assets.py
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the shipped Claude skills and agents into the user's ``~/.claude``.

Zweck:  Die Methode (Skill ``kicad-schaltplan`` + Agent ``schaltplan-build``) muss
        beim Nutzer landen, nicht nur im Repo liegen. Ohne diesen Schritt kennt der
        Agent die Tools, aber nicht den Ablauf.
Inputs: --dest <dir> (Default: ~/.claude), --check (nur melden, nichts schreiben)
Output: Kopierte Pfade auf stdout; Exit 1, wenn --check Drift findet
Deps:   stdlib. Kein KiCad, kein MCP-Paket — laeuft mit jedem Python 3.

Idempotent: gleicher Inhalt wird uebersprungen, geaenderter ueberschrieben. Ein
vom Nutzer angepasstes Asset wird ueberschrieben, weil das Repo die Quelle ist;
eigene Skills unter anderen Namen bleiben unberuehrt.

    python scripts/install_claude_assets.py
    python scripts/install_claude_assets.py --check
"""
from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_ROOT = os.path.join(REPO_ROOT, ".claude")
SUBTREES = ("skills", "agents")


def _pairs(dest_root: str) -> list[tuple[str, str]]:
    """(Quelle, Ziel) fuer jede auszuliefernde Datei."""
    out: list[tuple[str, str]] = []
    for sub in SUBTREES:
        src_base = os.path.join(SRC_ROOT, sub)
        if not os.path.isdir(src_base):
            continue
        for root, _dirs, files in os.walk(src_base):
            for name in files:
                src = os.path.join(root, name)
                rel = os.path.relpath(src, SRC_ROOT)
                out.append((src, os.path.join(dest_root, rel)))
    return sorted(out)


def main(argv: list[str] | None = None) -> int:
    """Kopiere die Assets nach ``--dest``; mit ``--check`` nur Drift melden."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--dest",
        default=os.path.join(os.path.expanduser("~"), ".claude"),
        help="Zielverzeichnis (Default: ~/.claude)",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="Nur pruefen, ob das Ziel aktuell ist; nichts schreiben",
    )
    args = ap.parse_args(argv)

    pairs = _pairs(args.dest)
    if not pairs:
        print(f"Keine Assets unter {SRC_ROOT} gefunden.", file=sys.stderr)
        return 1

    stale: list[str] = []
    written = 0
    for src, dst in pairs:
        current = os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False)
        if current:
            continue
        if args.check:
            stale.append(os.path.relpath(dst, args.dest))
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        written += 1

    if args.check:
        if stale:
            print("Nicht aktuell: " + ", ".join(stale))
            return 1
        print(f"Aktuell ({len(pairs)} Dateien).")
        return 0

    print(f"   {written} von {len(pairs)} Asset-Dateien nach {args.dest} kopiert")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

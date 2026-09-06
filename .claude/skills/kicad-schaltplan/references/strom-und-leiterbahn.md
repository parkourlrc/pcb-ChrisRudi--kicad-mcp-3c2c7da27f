<!-- .claude/skills/kicad-schaltplan/references/strom-und-leiterbahn.md -->
<!--
Zweck:  Uebergabe Schaltplan -> Layout. Haelt fest, warum der Strom je Schiene schon
        im Schaltplan feststehen muss, und was er fuer die Leiterbahnbreite bedeutet.
Input:  gelesen von SKILL.md (kicad-schaltplan)
Output: -
Deps:   kicad_mcp/utils/ampacity.py (IPC-2221); Tool check_ampacity
-->

# Strom je Schiene und was daraus wird

## Warum das in den Schaltplan gehört

Wie viel Strom eine Leiterbahn tragen darf, steht **nicht** im Layout. Es ist
Entwurfsabsicht (welches Netz führt wie viel Ampere) plus Physik (IPC-2221). Die
Absicht kennt nur, wer die Schaltung entwirft — beim Layout ist sie weg und wird
geraten.

Deshalb: jede Versorgungsschiene bekommt schon im Schaltplan einen Strom, und der
steht im Bericht. Ohne diese Zahl kann `check_ampacity` später nichts prüfen, und
eine zu dünne Leiterbahn fällt erst am warmen Board auf.

## Die Physik

IPC-2221 im üblichen Fit:

```
I = k * dT^0.44 * A^0.725
```

`I` in Ampere, `dT` als Übertemperatur in Kelvin, `A` als Querschnitt in mil².
`k = 0,048` für Außenlagen, `k = 0,024` für Innenlagen — Innenkupfer gibt die Wärme
etwa halb so gut ab. Eine Unze Kupfer je Quadratfuß entspricht 1,378 mil Dicke.

## Richtwerte

Mindestbreiten, mit der Formel aus `kicad_mcp/utils/ampacity.py` gerechnet. Reine
Strombelastbarkeit — Spannungsabfall und mechanische Robustheit sind separat zu prüfen.

| Strom | Außenlage, 1 oz, dT 10 K | Außenlage, 1 oz, dT 20 K | Außenlage, 2 oz, dT 10 K | Innenlage, 1 oz, dT 10 K |
|---|---|---|---|---|
| 0,1 A | 0,01 mm | 0,01 mm | 0,01 mm | 0,03 mm |
| 0,25 A | 0,04 mm | 0,03 mm | 0,02 mm | 0,12 mm |
| 0,5 A | 0,12 mm | 0,08 mm | 0,06 mm | 0,30 mm |
| 1 A | 0,30 mm | 0,20 mm | 0,15 mm | 0,78 mm |
| 2 A | 0,78 mm | 0,51 mm | 0,39 mm | 2,03 mm |
| 3 A | 1,37 mm | 0,90 mm | 0,68 mm | 3,56 mm |
| 5 A | 2,77 mm | 1,82 mm | 1,38 mm | 7,19 mm |
| 8 A | 5,29 mm | 3,47 mm | 2,64 mm | 13,76 mm |

Zwei Dinge, die die Tabelle sichtbar macht:

- Unter etwa 0,5 A ist die Strombelastbarkeit nie das Kriterium — dort entscheidet die
  Fertigungsuntergrenze des Herstellers, typisch 0,15 bis 0,2 mm.
- Innenlagen brauchen bei gleichem Strom rund die zweieinhalbfache Breite. Eine
  Versorgungsschiene auf einer Innenlage zu führen, ist darum eine Entscheidung, keine
  Verlegenheit.

Der Fit gilt im Chartbereich (bis etwa 35 A, dT 10 bis 100 K). Werte weit außerhalb
werden weiter gerechnet, aber nicht mehr sinnvoll.

## Übergabe ans Layout

Im Bericht zur Schaltung führt jedes Versorgungsnetz seinen Strom mit. Beim Layout
prüft `check_ampacity(pcb_path, ...)` die tatsächlichen Bahnbreiten dagegen —
board-weit, nicht Bahn für Bahn.

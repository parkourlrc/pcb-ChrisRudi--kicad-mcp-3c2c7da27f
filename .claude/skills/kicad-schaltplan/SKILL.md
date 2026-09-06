---
# .claude/skills/kicad-schaltplan/SKILL.md
# Zweck:  Methode, mit der aus einer Anforderung ein Schaltplan wird, der die
#         zwei Gates dieses Repos besteht (Netzlisten-Roundtrip + badness).
# Input:  Anforderung in Prosa, optional Datenblatt-PDF, optional bestehende .kicad_sch
# Output: .kicad_sch plus gemessene Abnahme-Evidenz
# Deps:   kicad-mcp MCP-Server (Schaltplan-, Generator-, ERC-, Netzlisten-Tools)
# Quelle: docs/schaltplan_regeln.md, kicad_mcp/training/templates/schematic/
name: kicad-schaltplan
description: |
  Schaltplan in KiCad entwerfen, erweitern oder reparieren - mit gemessener Abnahme
  statt "sieht gut aus". Triggert auf: Schaltung entwerfen, Schaltplan bauen, Netzteil
  auslegen, IC beschalten, Referenzdesign umsetzen, Bauteil platzieren, Pins verbinden,
  Stromlaufplan, Abblockkondensator, Versorgungsnetz;
  design a circuit, build a schematic, wire up an IC, implement this reference design,
  place a component, connect pins, power rail, decoupling.
argument-hint: "[Schaltungsbeschreibung oder Aufgabe]"
---

# Schaltplan-Entwurf mit kicad-mcp

Diese Skill ist die Methode, nicht die Werkzeugliste. Sie sagt, in welcher
Reihenfolge entschieden wird und woran der fertige Schaltplan gemessen wird.
Die exakten Tool-Namen je Schritt stehen in `references/tool-wahl.md`.

## Grundsatz: gemessen, nicht behauptet

Zwei Gates entscheiden, ob ein Schaltplan fertig ist. Beide sind Werkzeuge, keine
Meinungen:

1. **Elektrisch — gezeichnet = gewollt.** Aus dem `.kicad_sch` wird mit KiCads
   eigener Engine die Ist-Netzliste gezogen und pin-genau gegen die Soll-Netzliste
   verglichen. Kein Kurzschluss, kein zerfallenes Netz, kein ungewollt offener Pin.
2. **Optisch — an Profi-Referenzen geeicht.** Die Metrik `badness` ist so geeicht,
   dass echte Profi-Schaltpläne exakt 0 ergeben. `badness 0` heisst: nichts
   überdeckt etwas, Labels liegen frei von Körpern und Pin-Zonen, Leitungen sind
   orthogonal und auf dem Raster.

Daraus folgt die harte Regel dieser Skill: **niemals "der Schaltplan ist fertig"
sagen, ohne beide Zahlen genannt zu haben.** Konnte ein Gate nicht laufen, ist das
Ergebnis `UNVOLLSTAENDIG` mit Benennung der fehlenden Evidenz — nicht "bestanden
mit Einschränkung".

## Erste Entscheidung: Generator oder Patch

Das ist die wichtigste Weiche und sie wird zuerst gestellt.

| Situation | Weg |
|---|---|
| Neuer Schaltplan, Spec steht vollständig (jedes Teil mit Pins, jedes Netz mit Verbindungen) | **Generator.** Ein Aufruf erzeugt das ganze Blatt, platziert, verdrahtet und optimiert auf `badness`. |
| Bestehender Schaltplan soll erweitert oder korrigiert werden | **Patch.** Inkrementelle Tools, die nur anfassen, was genannt ist. |
| Neuer Schaltplan, aber Spec noch lückenhaft | Erst Spec vervollständigen (Vorlage, Datenblatt), dann Generator. |

Der Generator überschreibt die Zieldatei vollständig. Ein zweiter Lauf auf denselben
Pfad ist kein Merge. Wer eine bestehende Datei erweitern will, nimmt den Patch-Weg —
immer.

## Ablauf

### 1. Anforderung klären

Vor dem ersten Bauteil müssen feststehen: Versorgungsschienen mit Spannung **und
Strom**, Schnittstellen, Umgebungsbedingungen, und für jedes aktive Bauteil der
**exakte Herstellertyp samt Gehäusesuffix**. "Ein 3,3-V-Regler" ist keine
Anforderung, "AP2112K-3.3TRG1, SOT-23-5" ist eine.

Der Strom je Schiene ist keine Nebensache: er entscheidet später über die
Leiterbahnbreite (siehe `references/strom-und-leiterbahn.md`) und wird jetzt
festgehalten, nicht beim Layout geraten.

Ist ein Datenblatt vorhanden, wird es gelesen, nicht erinnert. Beschaltung und
Behandlung unbenutzter Pins kommen aus dem Datenblatt; wo stattdessen eine
Faustregel greift, wird sie ausdrücklich als Faustregel gekennzeichnet.

### 2. Vorlage vor Neuerfindung

Standardschaltungen werden nicht neu erfunden. Das Repo bringt 17 Schaltungs-Vorlagen
und 10 Referenz-Bausätze mit; die Liste mit Einsatzzweck steht in
`references/vorlagen.md`. Erst dort nachsehen, dann bauen. Eine gute eigene Schaltung
kann anschliessend selbst als Vorlage gespeichert werden.

### 3. Symbol wählen: Pin-NAME schlägt Pin-Nummer

Anforderungen beschreiben Pins semantisch ("NRST", "DRAIN", "IN1"). Pin-Nummern sind
gehäuseabhängig und in Prosa fast immer falsch. Beim Zuordnen zum Bibliothekssymbol
gilt darum: **Name zuerst, Nummer nur als Rückfallebene** — und nie auf einen bereits
vergebenen Pin.

Dazu die Pin-Zahl-Plausibilität: ein 11-poliges Teil bekommt kein 176-Pin-BGA-Symbol,
ein 4-poliger Quarz das Symbol mit Gehäusemasse. Passt kein Symbol sauber, ist die
ehrliche Platzhalter-Box besser als ein falsch belegtes Symbol.

Liegt ein Datenblatt vor, wird die Symbolwahl dagegen geprüft, nicht geschätzt. Ein
Symbol, dessen Pinout gegen das Datenblatt differiert, wird verworfen oder korrigiert —
nicht "passt schon".

### 4. Spec trocken prüfen

Vor dem ersten Schreibzugriff wird die Spec ohne Dateizugriff validiert:
Referenz-Kollisionen, unbekannte `lib_id`s, Überlappungen. Ein Fehler, den die
Trockenprüfung findet, kostet nichts; derselbe Fehler nach dem Schreiben kostet einen
Reparaturlauf.

### 5. Bauen

**Generator-Weg:** ein Aufruf, dann direkt zu Schritt 6.

**Patch-Weg**, in dieser Reihenfolge:

1. Symbole setzen (gruppiert, mit `group_id` — das macht spätere Verschiebungen und
   Löschungen zu einer Operation statt zu vielen).
2. Versorgung: **jeder** Versorgungspin bekommt sein eigenes Symbol — GND-Symbol nach
   unten, Schienen-Pfeil nach oben. Power-Netze werden nicht quer über das Blatt
   verdrahtet; KiCad vereint sie global über den Namen. Schienen ohne eigenes
   KiCad-Symbol bekommen Global-Labels.
3. Signale verbinden.
4. Bewusst unbenutzte Pins bekommen ein No-Connect-Flag. Das ist eine Aussage, kein
   Aufräumen: es unterscheidet "vergessen" von "absichtlich offen".
5. Annotieren.

### 6. Evidenz sammeln

Erst hier entsteht eine Aussage über Qualität. Alle folgenden Punkte sind Pflicht,
keine Auswahl:

- Netzliste ziehen und gegen die Soll-Netzliste diffen — Gate 1.
- `badness` messen — Gate 2.
- ERC laufen lassen. Jede Meldung wird eingeordnet: behoben, oder mit Begründung
  bewusst stehen gelassen. Eine unerklärte ERC-Meldung ist ein offener Punkt.
- Pin-Konflikte prüfen (mehrere Ausgänge auf einem Netz, Versorgung gegen Versorgung,
  offene Eingänge).
- Topologie-Audit auf fehlende Abblockung und Pull-ups.
- **Das Blatt als PNG rendern und ansehen.** Sind die Funktionsblöcke sichtbar
  gruppiert, überlappt nichts, steht alles innerhalb des Blattrahmens? Ein Schaltplan,
  der elektrisch korrekt und optisch unlesbar ist, ist nicht fertig.

### 7. Fixen und nachprüfen

Jeder Befund wird bis zur Koordinate verfolgt, bevor etwas geändert wird — Wurzelursache
statt Symptom. Nach jeder Änderung laufen die Gates erneut. Eine Änderung, die ein Gate
verschlechtert, wird zurückgenommen, egal wie plausibel sie war.

## Platzierungsregeln

| Element | Position |
|---|---|
| Eingänge, Eingangsstecker | links |
| Ausgänge, Ausgangsstecker | rechts |
| Spannungsregler, Versorgungsblock | oben, als eigener Block |
| GND-Symbole | unten |
| Abblockkondensatoren | unmittelbar am zugehörigen IC |
| Filter- und Siebglieder | am Signal, das sie filtern |

- Raster 1,27 mm, Signalfluss links nach rechts.
- **Luft ist eine Anforderung, kein Rest.** Ein Körperabstand unter 2,54 mm ist
  Gedränge. Bauteile ohne gemeinsames Signalnetz halten zusätzlich einen Rasterpunkt
  Abstand — Nähe ohne elektrischen Grund ist Gedränge. Pin-reiche ICs ab zehn Pins
  brauchen einen zusätzlichen Hof für Pin-Namen und den Label-Korridor.
- **Pins dürfen nie aufeinander liegen.** Pin auf Pin ist in KiCad eine harte
  Verbindung, kein optischer Schönheitsfehler.
- R, C und L an GND oder einer Schiene stehen **senkrecht**, mit dem Power-Symbol
  direkt darüber oder darunter. Das ist die Konvention, an der ein Mensch den
  Abblock-C und den Pull-up auf einen Blick erkennt.
- Wiederholte Teilschaltungen sehen identisch aus und werden als starre Formation
  bewegt, nie einzeln verschoben.
- Referenz- und Werttexte ragen in freien Raum, nie über den Nachbarn.

## Verdrahtungsregeln

- **Jeder verdrahtete Pin bekommt einen kurzen axialen Stub.** Routen laufen von
  Stub-Spitze zu Stub-Spitze, nie durch den eigenen Körper.
- **Vor jeder Leitung prüfen, ob sie ein fremdes Netz berührt** — gemeinsamer
  Endpunkt, Endpunkt auf einem fremden Segment, kollineare Überlappung, fremder Pin
  auf dem Weg. Bei Konflikt: andere Richtung oder Länge. Niemals blind zeichnen.
- Kreuzungen sind erlaubt, Leitungen übereinander nicht.
- **T-Abzweig heisst Junction-Punkt.** Ohne Junction ist der Abzweig keine Verbindung.
- Ein Label ohne Draht verbindet nichts. Heilungs-Labels sitzen an der Stub-Spitze,
  auf dem Draht, nicht am Pin.
- Labels zeigen vom Bauteil weg, mit mindestens 5 mm eigener Leitung, und laufen nie
  längs durch die Pin-Nummern-Spalte.
- Schienennamen normalisieren (P3V3 wird +3V3), bevor sie ins Blatt gehen.

Die elektrische Begründung zu jeder dieser Regeln steht in
`references/pin-und-netz-regeln.md`.

## Bekannte Grenze: ein Blatt

Dieser Server hat **keine** Werkzeuge für hierarchische Blätter. Alles landet auf
einem Blatt. Wächst ein Entwurf darüber hinaus (Faustregel: mehr als etwa 40 Symbole
oder mehr als drei klar getrennte Funktionsgruppen), wird das gesagt, statt das Blatt
zu überfüllen — die Aufteilung macht der Mensch dann in Eeschema.

## Abnahme

Nicht "fertig" melden, solange eines davon offen ist:

- Netzlisten-Diff sauber, Abweichungen einzeln begründet.
- `badness` genannt, und jeder Beitrag ungleich null benannt.
- ERC gelaufen, jede Meldung behoben oder begründet.
- Keine unerklärten Pin-Konflikte.
- Beschaltung und Behandlung unbenutzter Pins gegen das Datenblatt belegt; geratene
  Werte als geraten gekennzeichnet.
- Gerendertes Blatt angesehen: Gruppen erkennbar, nichts überdeckt, nichts ausserhalb
  des Rahmens.
- Alle Referenzen und Werte aufgelöst, keine offenen `?`.

Konnte ein Punkt nicht geprüft werden, lautet das Ergebnis `UNVOLLSTAENDIG` und nennt,
welche Evidenz fehlt und warum.

## Ausgabeformat

```markdown
## Was gebaut wurde
[ein bis zwei Sätze]

## Bauteile
| Ref | Wert | lib_id | Zweck |

## Netze (die tragenden)
| Netz | Pins | Zweck | Strom |

## Abnahme
- Netzlisten-Diff: [sauber / Abweichungen mit Begründung / BLOCKIERT]
- badness: [Zahl, Beiträge ungleich null einzeln]
- ERC: [Anzahl je Schweregrad, jede Meldung eingeordnet]
- Pin-Konflikte: [Befund]
- Sichtprüfung am Render: [Gruppen / Überdeckung / Blattrahmen]
- Gesamt: [VOLLSTAENDIG / UNVOLLSTAENDIG + fehlende Evidenz]

## Offene Punkte
- [was der Mensch entscheiden muss]
```

## Referenzen

- `references/tool-wahl.md` — welches Tool in welchem Schritt, mit echten Argumenten
- `references/vorlagen.md` — die 17 Vorlagen und 10 Bausätze mit Einsatzzweck
- `references/pin-und-netz-regeln.md` — die elektrische Begründung der Regeln oben
- `references/strom-und-leiterbahn.md` — Strom je Schiene zur Leiterbahnbreite (IPC-2221)

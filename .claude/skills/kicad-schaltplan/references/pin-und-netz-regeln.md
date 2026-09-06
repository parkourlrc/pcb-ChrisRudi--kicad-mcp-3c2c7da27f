<!-- .claude/skills/kicad-schaltplan/references/pin-und-netz-regeln.md -->
<!--
Zweck:  Elektrische Begruendung der Platzierungs- und Verdrahtungsregeln aus SKILL.md.
        Beantwortet "warum", damit die Regel im Zweifel richtig gebeugt wird.
Input:  gelesen von SKILL.md (kicad-schaltplan)
Output: -
Deps:   docs/schaltplan_regeln.md (die im Code verankerte Fassung)
-->

# Warum diese Regeln gelten

Jede Regel unten hat eine elektrische oder messbare Ursache. Wer die Ursache kennt,
weiss auch, wann die Regel ausnahmsweise nicht greift.

## Pin-Name schlägt Pin-Nummer

Pin-**Nummern** hängen am Gehäuse: derselbe Chip hat in SOIC, QFN und BGA verschiedene
Nummern für dieselbe Funktion. Pin-**Namen** hängen an der Funktion und sind stabil.
Eine Anforderung in Prosa nennt darum fast immer Namen, und eine dort genannte Nummer
ist häufiger falsch als richtig.

Beim Zuordnen zusätzlich beachten: Namen tragen Dekoration (`~{RESET}` für aktiv-low),
Slash-Aliasse (`TXD0/MODE0`), gängige Synonyme (NRST und RST, DRAIN und D), und
gestapelte Massegruppen. Ein Name, der nicht sauber trifft, bleibt **offen** — ein
falsch verbundener Pin ist schlimmer als ein offener, weil er durch jede Prüfung
rutscht.

**Pin-Zahl-Plausibilität:** Passt die Pin-Zahl des Symbols nicht zum Teil, ist das
Symbol falsch, auch wenn der Name stimmt. Ein 11-poliges Teil bekommt eher die
ehrliche Platzhalter-Box als ein 176-Pin-BGA. Ein vierpoliger Quarz braucht das
Symbol mit Gehäusemasse, nicht das zweipolige.

## Pin auf Pin ist ein Kurzschluss

In KiCad ist Deckungsgleichheit von zwei Pins eine **elektrische Verbindung**, kein
optischer Fehler. Zwei versehentlich übereinander gelegte Bauteile sind darum ein
Kurzschluss, den kein Blick auf das Blatt zeigt — nur die Netzliste. Deshalb ist
Kollisionsauflösung nach dem Platzieren Pflicht und nicht Kosmetik.

Gleiches gilt für Drähte: Ein Drahtendpunkt auf einem Pin ist ein Anschluss. Ein Draht,
der über einen fremden Pin **läuft**, ist ebenfalls ein Anschluss. Deshalb wird vor
jeder Leitung geprüft, was auf dem Weg liegt.

## Luft ist eine Anforderung

Ein Schaltplan wird von Menschen gelesen. Beschriftungen brauchen Platz, und Platz muss
beim Platzieren freigehalten werden — hinterher ist er weg. Konkret:

- Körperabstand unter 2,54 mm zählt als Gedränge.
- Bauteile **ohne** gemeinsames Signalnetz halten einen zusätzlichen Rasterpunkt
  Abstand. Nähe ohne elektrischen Grund ist Zufall und liest sich als Zusammenhang,
  den es nicht gibt. Verbundene Bauteile dürfen näher: sie haben einen Grund.
- ICs ab zehn Pins bekommen zusätzlichen Hof — Pin-Namen und Label-Korridor brauchen
  ihn, und wer ihn nicht lässt, baut die Überdeckung selbst ein.

## Senkrechte Passive an Schienen

R, C und L, die gegen GND oder eine Versorgungsschiene gehen, stehen senkrecht mit dem
Power-Symbol direkt darüber oder darunter. Das ist reine Lesbarkeitskonvention, aber
eine starke: An dieser Silhouette erkennt ein Mensch Abblock-C und Pull-up, ohne dem
Draht zu folgen. Der Layout-Optimierer darf diese Rotation nicht wegdrehen.

## Versorgungssymbol an jeden Pin

Power-Netze werden **nicht** quer über das Blatt verdrahtet. Jeder GND-Pin bekommt sein
eigenes GND-Symbol nach unten, jeder Versorgungspin seinen Pfeil nach oben. KiCad
vereint diese Symbole global über den Namen — die Verbindung entsteht also, ohne dass
eine einzige lange Leitung das Blatt zerschneidet.

Schienen, für die KiCad kein Symbol hat (VIN, VBUS in manchen Bibliotheken), bekommen
Global-Labels mit derselben Wirkung. Schreibweisen vorher normalisieren: `P3V3` und
`+3V3` sind für KiCad zwei verschiedene Netze.

## Stub, Konflikt-Registry, Junction

**Stub:** Jeder verdrahtete Pin bekommt eine kurze axiale Leitung aus dem Bauteil
heraus. Routen laufen von Stub-Spitze zu Stub-Spitze. Ohne Stub startet die Leitung im
Bauteilkörper und läuft potenziell durch eigene Pins.

**Konflikt-Registry:** Vor jeder Leitung und jedem Stub wird geprüft, ob sie ein fremdes
Netz berührt. Vier Fälle zählen als Berührung: gemeinsamer Endpunkt, Endpunkt auf einem
fremden Segment, kollineare Überlappung, fremder Pin auf dem Weg. Bei Konflikt wird
Richtung oder Länge geändert, nicht blind gezeichnet.

**Junction:** Ein T-Abzweig ohne Junction-Punkt ist **keine** Verbindung — die Leitungen
kreuzen sich nur. Umgekehrt darf nie ein Junction zwischen zwei verschiedene Netze
gesetzt werden; das wäre der Kurzschluss, den man gerade vermeiden wollte. Kreuzungen
ohne Junction sind erlaubt und normal; Leitungen exakt übereinander sind es nicht.

**Kollineare Segmente** dürfen nur bei geteiltem Endpunkt vereinigt werden. Gleicher
Knoten heisst gleiches Netz; ohne geteilten Endpunkt wäre der Merge selbst der
Kurzschluss.

## Labels

Ein Label ohne Draht verbindet nichts — es ist Text. Jedes Label sitzt an einer
Stub-Spitze auf dem Draht, nie direkt am Pin.

Labels zeigen vom Bauteil weg, mit mindestens 5 mm eigener Leitung, und laufen nie
längs durch die Pin-Nummern-Spalte (Körperkante plus etwa 2,84 mm). Bei gedrehten
Bauteilen muss der Property-Winkel gegenrotiert werden, sonst rendert KiCad den Text
relativ zur Symbolrotation und aus `10u` und `C1` wird `10uC1`.

**Selbstheilung:** Zerfällt ein Netz, weil eine Kante nicht routbar war, bekommt jede
verbliebene Komponente ein gleichnamiges Label. KiCad vereint über den Namen. Das ist
die Rettung, nicht der Normalfall — im Bericht gehört sie erwähnt.

## Determinismus

Gleiche Eingabe muss dasselbe Blatt ergeben. Nie über eine unsortierte Menge
iterieren, wenn das Ergebnis davon abhängt. Ein Schaltplan, der sich bei jedem Lauf
anders anordnet, macht jeden Diff und jede Messung wertlos.

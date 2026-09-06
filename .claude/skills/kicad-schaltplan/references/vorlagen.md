<!-- .claude/skills/kicad-schaltplan/references/vorlagen.md -->
<!--
Zweck:  Katalog der mitgelieferten Schaltungsvorlagen und Referenz-Bausaetze, damit
        Standardschaltungen nachgeschlagen statt neu erfunden werden.
Input:  gelesen von SKILL.md (kicad-schaltplan)
Output: -
Deps:   kicad_mcp/training/templates/schematic/, kicad_mcp/resources/data/demo_kits/
-->

# Vorlagen und Referenz-Bausätze

Vor jeder Standardschaltung hier nachsehen. Eine Vorlage ist ein Startpunkt mit
belegten Werten, kein fertiger Entwurf: Werte gegen die konkrete Anforderung und das
Datenblatt prüfen.

## Schaltungsvorlagen

Aus 27 ausgewerteten Referenzschaltplänen destilliert. Materialisieren mit
`apply_template_block(template_id, ...)`.

| template_id | Einsatz |
|---|---|
| `linear_voltage_regulator` | Linearregler (7805, LDO) mit Ein- und Ausgangskondensatoren |
| `smps_buck_converter` | Abwärts-Schaltregler mit Drossel, Diode und Siebkondensatoren |
| `ups_battery_backup` | USV / Batteriepuffer mit Lader, Komparator-Überwachung, Relaisumschaltung |
| `mcu_system` | MCU mit Peripherie (LCD, Sensoren, RS232, Display, Motor) |
| `esp32_basic` | ESP32-Grundbeschaltung mit Abblockung, LDO und USB-Buchse |
| `i2c_sensor` | I2C-Sensorknoten: MCU, Pull-ups, Sensor-IC, Stecker |
| `isp_programmer` | ISP- oder JTAG-Programmierschnittstelle mit Treiber-IC und Stecker |
| `h_bridge` | H-Brücken-Motortreiber mit Freilaufdioden, Abblockung, Steckern |
| `mosfet_power_stage` | MOSFET-Leistungsendstufe, opamp-getrieben (H-Brücke, Klasse D) |
| `relay_driver` | Transistor-Relaistreiber mit Freilaufdiode |
| `sensor_driver_actuator` | Sensor, Signalaufbereitung, Transistor- oder MOSFET-Treiber, Aktor |
| `opamp_signal_chain` | Opamp-Signalkette: Komparator, Filter, Verstärker, Referenz |
| `push_pull_amplifier` | Komplementäre Gegentaktendstufe mit NPN/PNP-Symmetrie |
| `audio_amplifier_ic` | Audio-Verstärker-IC (LM386, TDA2030, TBA820M), minimale Außenbeschaltung |
| `ir_sensor_logic` | IR-Sensor oder Fotodetektor mit Komparator- und Logikaufbereitung |
| `timer_counter_output` | 555, 4060 oder 4017 auf Zähler mit LED-, Relais- oder Summerausgang |
| `universal_placement_rules` | Keine Schaltung: die extrahierten Platzierungs-Defaults |

## Referenz-Bausätze

Vollständige, gebaute Beispiele mit verifizierten Pinouts. Als Muster lesen, wenn eine
ähnliche Aufgabe ansteht — sie zeigen den Zielzustand, nicht nur die Regel.

| Bausatz | Inhalt |
|---|---|
| `usb_sensor_hub` | USB-C-Sensor-Hub: STM32F103-Klasse LQFP-48, 8-MHz-Quarz mit Load-Caps, I2C-Sensor mit Pull-ups. Mit Referenz-PCB. |
| `ethernet_device` | MCU-MAC LQFP-48, LAN8720 RMII-PHY, RJ45-Magjack. Mit Referenz-PCB. |
| `buck_converter` | MP1584 auf 5 V nach MPS-Datenblatt, Pinout verifiziert |
| `motor_driver` | DRV8871 H-Brücke nach TI SLVSCY9B, Pinout verifiziert |
| `audio_amp` | LM386 Minimalapplikation, Verstärkung 20 (Pins 1 und 8 offen), nach TI-Datenblatt |
| `ac_dc_supply` | Isoliertes AC-DC-Netzteil 230 V auf 5 V (Sperrwandler) mit Sicherung und Brückengleichrichter |
| `led_ring` | Sechs WS2812B in Reihe auf rundem Board, Stütz-C je Gruppe |
| `sketch_to_copper` | Kleiner Leistungspfad 12 V auf 5 V (AMS1117) zum interaktiven Routen |
| `production_ready` | Dichtes 74HC595-Breakout mit absichtlich fast gleichen R/C-Werten — Testfall für Verwechslung |

Der `ac_dc_supply` führt Netzspannung. Für Schaltungen mit Netzbezug ist der
Sicherheitsabstand keine Stilfrage: `get_safety_spacing` fragen, nicht schätzen.

## Eigene Vorlagen

Ein Schaltplan, der beide Gates besteht und wiederverwendbar ist, gehört gesichert:
`save_circuit_template(schematic_path, name, description)`. `list_circuit_templates()`
zeigt danach eigene und mitgelieferte gemeinsam.

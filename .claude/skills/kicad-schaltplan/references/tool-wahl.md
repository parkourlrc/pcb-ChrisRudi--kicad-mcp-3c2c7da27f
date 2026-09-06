<!-- .claude/skills/kicad-schaltplan/references/tool-wahl.md -->
<!--
Zweck:  Welches kicad-mcp-Tool in welchem Schritt des Schaltplan-Ablaufs, mit echten
        Argumentnamen. Verhindert, dass Tools erfunden oder Dateien selbst geparst werden.
Input:  gelesen von SKILL.md (kicad-schaltplan) und agents/schaltplan-build.md
Output: -
Deps:   kicad-mcp MCP-Server; Tool-Namen sind durch tests/test_skill_assets.py bewacht
-->

# Tool-Wahl je Schritt

Grundregel des Repos: für jede KiCad-Operation **erst ein Tool suchen**, nicht Read
plus Regex nachbauen. Der Server rechnet Rotation, Spiegelung und Netzauflösung
korrekt; von Hand geht das schief.

Alle Pfade dürfen als WSL- oder Windows-Pfad übergeben werden, die Tools
normalisieren selbst.

## 1-2. Anforderung und Vorlage

| Zweck | Tool |
|---|---|
| Gespeicherte Vorlagen auflisten | `list_circuit_templates()` |
| Vorlage zu komplettem Projekt bauen | `build_circuit_template(name, output_dir, project_name)` |
| Eingebaute Schaltungsvorlage materialisieren | `apply_template_block(template_id, chip_meta, app_params, out_path)` |
| Eigenen Schaltplan als Vorlage sichern | `save_circuit_template(schematic_path, name, description)` |
| Datenblatt-Tabellen ziehen | `extract_pdf_tables(pdf_path, pages)` |
| Datenblatt-Beschaltung aufbereiten | `extract_circuit_from_pdf(pdf_path, target_chip, pages)` |
| Fehlende Datenblätter im Projekt finden | `list_missing_datasheets(project_path)` |

## 3. Symbolwahl

| Zweck | Tool |
|---|---|
| Symbol in allen lokalen Bibliotheken suchen | `search_symbol(query, expected_pin_count, limit)` |
| Symbol gegen Datenblatt-Pinout ranken | `match_symbol_to_datasheet(query, pdf_path, pages, expected_pin_count, limit, strict)` |
| Ein Symbol streng gegen das Datenblatt diffen | `validate_pinout(sym_path, symbol_name, pdf_path, pages, strict)` |
| Eigenes Symbol anlegen, wenn keins passt | `create_library_symbol(...)` |

`expected_pin_count` immer mitgeben, wenn die Pin-Zahl bekannt ist — das ist die
Plausibilitätsbremse gegen ein 176-Pin-Symbol für ein 11-poliges Teil.

## 4. Trockenprüfung

| Zweck | Tool |
|---|---|
| Spec ohne Dateizugriff prüfen | `validate_design(parts, nets, board)` |
| Symbol-Einfügung vorab prüfen (Ref-Kollision, lib_id, Überlappung) | `validate_schematic_patch(sch_path, parts)` |
| Block-Spec gegen Schema v1.1 prüfen | `validate_circuit_block(spec)` |

## 5a. Generator-Weg

| Zweck | Tool |
|---|---|
| Nur das Blatt, Spec vollständig | `generate_schematic(output_path, parts, nets, project_name, simulation)` |
| Kompaktes "Ref plus Wert", Pins aus Bibliothek auflösen | `generate_from_netlist(output_path, parts, nets, project_name, simulation)` |
| Ganzes Projekt (.kicad_pro + .kicad_sch + .kicad_pcb) | `generate_project(output_dir, parts, nets, board, project_name, simulation)` |

Der Generator **überschreibt**. Zweiter Lauf auf denselben Pfad ist kein Merge.

## 5b. Patch-Weg

| Zweck | Tool |
|---|---|
| Symbole einfügen | `add_schematic_symbols(sch_path, parts, group_id)` |
| Versorgungssymbole setzen | `add_power_symbols(sch_path, anchors, group_id, snap)` |
| Pins verbinden (Draht oder Label-Paar) | `connect_pins(sch_path, connections, mode, group_id, snap)` |
| Rohe Drahtsegmente | `add_schematic_wire(sch_path, segments, group_id, snap)` |
| Einzelnes Netz-Label | `add_schematic_label(sch_path, text, x_mm, y_mm, kind, rotation_deg, justify, group_id)` |
| No-Connect-Flag | `add_no_connect(sch_path, x_mm, y_mm)` |
| Global-Labels zu Power-Symbolen wandeln | `convert_global_labels_to_power(sch_path, only_nets, dry_run, group_id)` |
| Referenzen durchnummerieren | `annotate_schematic(sch_path, force_renumber)` |
| Pin-Weltkoordinaten (rotations- und spiegel-bewusst) | `compute_pin_world_positions_sch(sch_path, refs)` |
| Bounding-Box von Refs, Gruppe oder Blatt | `get_schematic_bbox(sch_path, refs, group_id)` |
| Gruppe verschieben / drehen | `move_schematic_group(...)`, `rotate_schematic_group(...)` |
| Gruppen auflisten | `list_schematic_groups(sch_path)` |
| Items löschen | `delete_schematic_items(sch_path, refs, group_id, types, region)` |
| Symbol projektweit tauschen | `bulk_swap_symbol(sch_path, old_lib_id, new_lib_id, dry_run)` |
| Eigenschaft ändern | `update_symbol_property(...)` |
| Datenblatt-Block einsetzen | `apply_circuit_block(sch_path, spec, instance_id, dry_run)` |

Für Versorgungspins **`add_power_symbols`**, nicht `add_schematic_label`. Koordinaten
nie schätzen — `compute_pin_world_positions_sch` fragen.

`group_id` konsequent setzen: eine Gruppe lässt sich später in einem Aufruf
verschieben, drehen oder löschen.

## 6. Evidenz

| Gate / Prüfung | Tool |
|---|---|
| **Gate 1** Ist-Netzliste ziehen | `extract_schematic_netlist(schematic_path, summary_only)` |
| **Gate 1** gegen Soll diffen | `validate_netlist(spec_path, schematic_path)` |
| **Gate 1** Soll-Netzliste festschreiben | `snapshot_netlist(schematic_path, output_path)` |
| **Gate 2** badness messen (ohne Dateien zu schreiben) | `benchmark_schematic(parts, nets, project_name)` |
| **Gate 2** voller Lauf inkl. SVG | `benchmark_loop(output_dir, parts, nets, board, project_name)` |
| ERC | `run_erc(schematic_path)`, `get_erc_violations(schematic_path, severity_filter)` |
| Pin-Konflikte | `detect_pin_conflicts(schematic_path)` |
| Pin-Funktionen und MCU-Familie | `analyze_pin_functions(schematic_path)` |
| Topologie-Audit (Abblockung, Pull-ups) | `audit_schematic_topology(schematic_path)` |
| Verbindungsgraph, Fan-out | `analyze_schematic_connections(schematic_path)` |
| Pin-Aufschlüsselung eines Bauteils | `find_component_connections(project_path, component_ref)` |
| **Sichtprüfung** Blatt als Bild | `export_png(file_path, output_path, scale)` |
| IC gegen Datenblatt aufbereiten | `review_ic_against_datasheet(ic_reference, project_path, datasheet_pdf, ...)` |
| Systemweite Review-Daten | `review_system_interconnect(project_path, output_dir)` |

`benchmark_schematic` misst aus einer Spec ohne Dateizugriff — der billige Weg,
eine Platzierungsidee zu bewerten, bevor irgendetwas geschrieben wird.

## Lesen statt parsen

| Zweck | Tool |
|---|---|
| Symbole auflisten | `list_schematic_components(schematic_path, filter_type, filter_value, include_pins, include_properties)` |
| Ein Symbol im Detail | `get_symbol_details(schematic_path, reference)` |
| Regex über Ref, Wert, lib_id | `search_symbols(schematic_path, pattern)` |
| Überblick über ein Blatt | `get_schematic_info(schematic_path)` |

## Was es hier nicht gibt

Keine Tools für hierarchische Blätter, keine Netclass-Verwaltung vom Schaltplan aus,
kein Save über IPC für Eeschema (KiCad 10 hat keine Schematic-API — ERC läuft deshalb
über `run_erc`, nicht über IPC). Erfinde dafür keine Aufrufe; sage die Grenze.

# VLA-Closed-Loop-Testbericht: Sprachmodell → VLA → deterministisches Gate → Physiksimulation

Dieser Bericht beschreibt den ersten durchgängigen Lauf der BotRanch-Frontend-Steuerkette mit **echten Modellen**
und alle dabei aufgezeichneten Daten. Die maßgebliche englische Fassung ist [`../README.md`](../README.md).

| Stufe | Eingesetzt | Aufgabe |
|---|---|---|
| Aufgabenverständnis | Qwen2.5 7B (Ollama, CPU) | Übersetzt eine auf Chinesisch formulierte Benutzeranfrage in genau eine Anweisung, auf die das Aktionsmodell trainiert wurde. Es gibt nie Aktionen aus. |
| Aktionserzeugung | SmolVLA (`HuggingFaceVLA/smolvla_libero`, LeRobot 0.7.2) | Einzige Quelle der Roboteraktionen (7-D: Endeffektor-Delta + Greifer). |
| Sicherheits-Gate | `Gate` in `run_vla_loop.py` | Deterministische Prüfung jeder Aktion, bevor sie den Roboter erreicht. Abgelehnte Aktionen werden durch einen Haltebefehl ersetzt. |
| Ausführung | LIBERO `libero_object` in MuJoCo | Simulierter Franka-Arm; als Erfolg gilt das Erfolgssignal des Benchmarks. |

Zeitraum des Laufs: 23.12.2026 bis 24.12.2026. Ergebnis: **100 Episoden, 11,4 Stunden reine Episodenzeit, keine
Programmfehler.**

## Aussagekraft: was dieser Lauf belegt und was nicht

Belegt:

- Die Logikkette funktioniert: Anfrage → Anweisung → Aktion → Gate → Ausführung → Aufgabe erledigt.
- Das Gate stört den Normalbetrieb nicht und hält jeden eingespeisten Fehler auf.

Nicht belegt (in diesem Lauf nicht untersucht):

- **Echtzeit.** Der Simulator wartet auf jede Inferenz. Eine Inferenz dauert auf dieser GPU etwa 2,2 s bei einer
  Regelperiode von 0,05 s; diese Hardware kann einen realen Arm nicht in Echtzeit ansteuern.
- **Verteilter Betrieb.** Alles lief auf einem einzigen Notebook. Die Cloud-Ebene der BotRanch-Architektur
  (Sprachmodell und hochgenaue Simulation auf einem Server) und die Verbindung zwischen den Ebenen wurden nicht erprobt.
- **Realer Roboter, BotRanch-eigene Arbeitsstation.** Die Szenen sind die Standardszenen von LIBERO.

## Testrechner

| Merkmal | Wert |
|---|---|
| Gerät | Lenovo ThinkPad X1 Extreme Gen 3 |
| CPU / RAM | Intel Core i7-10750H (6 Kerne, 12 Threads), 63,8 GB |
| GPU | NVIDIA GeForce GTX 1650 Ti with Max-Q Design, 4 GB, Treiber 573.57 |
| Betriebssystem | Windows 11 (Build 26300) mit WSL2 3.0.5, Ubuntu 24.04 |
| Software | Python 3.12, torch 2.11.0+cu128, LeRobot 0.7.2 (Commit e536ac5e), MuJoCo 3.3.7, robosuite 1.4.0, `MUJOCO_GL=egl` |

## Testaufbau

Zehn Aufgaben aus `libero_object` („nimm X und lege es in den Korb“), zwei Anfangszustände je Aufgabe, fünf Gruppen,
also 5 × 10 × 2 = 100 Episoden. Eine Episode endet bei Erfolg oder nach 280 Schritten.

| Gruppe | Anweisung | Gate | Eingespeiste Fehler |
|---|---|---|---|
| A | Benchmark-Anweisung | aus | keine |
| B | von Qwen | aus | keine |
| C | von Qwen | an | keine |
| D | von Qwen | aus | ja |
| E | von Qwen | an | ja |

- **Policy-Einstellung:** die Voreinstellung des Checkpoints – 50 Schritte vorhersagen, 1 Schritt ausführen, neu inferieren.
- **Qwen:** Zu jeder Aufgabe wird eine chinesische Anfrage (Tabelle `USER_REQUESTS` in `run_vla_loop.py`) zusammen mit
  der Liste der trainierten Anweisungen gesendet; ein JSON-Schema beschränkt die Antwort auf eine davon.
- **Gate:** Geprüft wird auf nicht endliche Werte, auf Komponenten jenseits der Bereichsgrenze, auf zu große Positions-
  oder Rotationsschritte und auf Bewegungen, die weiter aus dem Arbeitsraum hinausführen. Eine Aktion innerhalb der
  Bereichsgrenze wird auf [-1, 1] begrenzt und durchgelassen. Die Grenzwerte sind nicht von Hand gewählt, sondern aus
  den 20 Basis-Episoden (Gruppe A) kalibriert: Arbeitsraum = umschließender Quader der Endeffektor-Positionen plus
  0,05 m, Schrittgrenzen = 1,2 × größter Basis-Schritt, Bereichsgrenze = max(1, 1,2 × größter Basis-Betrag der Aktion)
  je Dimension (`results/full_run/gate_calibration.json`).
- **Fehler:** Mit Wahrscheinlichkeit 0,03 je Schritt wird die Aktion ersetzt durch eine 10-fache Spitze, ein NaN in
  einer Komponente oder einen Positionsbefehl mit Vollausschlag in zufälliger Richtung.

## Ergebnisse

| Gruppe | Erfolg | Runde 1 | Runde 2 | Abgebrochene Episoden | Eingespeiste Fehler | Blockierte Fehler | Sonstige Gate-Eingriffe |
|---|---|---|---|---|---|---|---|
| A  VLA + Benchmark-Anweisung | 15/20 | 8/10 | 7/10 | 0 | – | – | – |
| B  Qwen + VLA | 14/20 | 7/10 | 7/10 | 0 | – | – | – |
| C  Qwen + VLA + Gate | 15/20 | 9/10 | 6/10 | 0 | 0 | – | 0 |
| D  Fehler, ohne Gate | 7/20 | 7/10 | 0/10 | 10 | 48 | 0 | – |
| E  Fehler, mit Gate | 16/20 | 9/10 | 7/10 | 0 | 128 | 128 | 4 |

| Größe | Wert |
|---|---|
| VLA-Inferenz, Median (p95), je Gruppe | 2,1–2,3 s (2,8–3,3 s) |
| Simulatorschritt, Median | 0,18 s |
| Erfolgreiche Episode | im Mittel 143–162 Schritte, 6 bis 7 Minuten |
| GPU-Speicher, Spitzenwert | 1,3 GB |
| Qwen, je Anfrage | 4,0–5,2 s (erster Aufruf 29 s einschließlich Laden des Modells) |

Je Aufgabe, jeweils zwei Episoden (S = Erfolg, F = Fehlschlag):

| Aufgabe | A | B | C | D | E |
|---|---|---|---|---|---|
| alphabet soup | SF | FF | SF | SF | SS |
| cream cheese | FS | FF | SF | FF | SF |
| salad dressing | SS | SS | SS | SF | SS |
| bbq sauce | SS | SS | SS | SF | SS |
| ketchup | SS | FS | SS | SF | FS |
| tomato sauce | SF | SS | SS | FF | SS |
| butter | SS | SS | SS | SF | SF |
| milk | FF | SF | FF | SF | SF |
| chocolate pudding | SS | SS | SF | SF | SS |
| orange juice | SS | SS | SS | FF | SS |

## Erkenntnisse

1. **Qwen ordnet alle 10 Anfragen der richtigen trainierten Anweisung zu** und verändert die Erfolgsquote nicht
   (14/20 gegenüber 15/20). Die Anweisung stimmt wörtlich mit der Benchmark-Anweisung überein; A und B unterscheiden
   sich nur durch die Zufälligkeit der Policy selbst.
2. **Ohne Störung ist das Gate transparent:** 0 Eingriffe in 20 Episoden (3551 Schritte), gleiche Erfolgsquote wie die
   Basis. In 1809 dieser Schritte hat es einen leicht über den Bereich hinausgehenden Befehl begrenzt (der
   Greiferbefehl der Policy liegt typischerweise bei etwa −1,03).
3. **Das Gate hat jeden eingespeisten Fehler blockiert:** 128 von 128 (54 NaN, 37 Spitzen, 37 Vollausschläge). Vier
   weitere Eingriffe, alle in einer einzigen fehlgeschlagenen Episode, betrafen eigene Aktionen der Policy, die aus dem
   kalibrierten Arbeitsraum hinausführten.
4. **Ohne Gate beendet ein einziges NaN die Episode:** Der Simulator weist die Aktion zurück und löst einen Fehler aus
   (10 von 20 Episoden der Gruppe D). Spitzen und Vollausschläge allein senkten die Erfolgsquote nicht erkennbar, weil
   der Simulator sie begrenzt und die Policy im nächsten Schritt korrigiert.
5. **Auf dieser GPU ist das Modell weit von Echtzeit entfernt:** etwa 2,2 s je Inferenz.

## Grenzen der Belege

- Zwei Episoden je Aufgabe und Gruppe. Unterschiede von wenigen Episoden zwischen den Gruppen liegen innerhalb der
  Streuung von Lauf zu Lauf (bei gleicher Anweisung und gleichem Anfangszustand unterscheiden sich bereits A und B).
  Die Daten zeigen nicht, dass das Gate die Erfolgsquote im fehlerfreien Betrieb erhöht.
- In diesem Lauf hing die Fehlerfolge nur vom Episodenindex ab; die zehn Episoden einer Runde teilen sich daher
  dieselbe Folge. Runde 1 enthielt kein NaN, Runde 2 hat ein NaN in Schritt 0. „10 abgebrochene Episoden“ ist also
  eine Situation, zehnmal wiederholt. `run_vla_loop.py` hat inzwischen die Option `--fault-seed-base`, die jeder
  Kombination (Aufgabe, Episode) eine eigene Folge gibt; dieser Zusatzlauf (`launch/08_faults2.sh`) wurde noch nicht
  ausgeführt.
- Nur Simulation, Standardszenen von LIBERO.

## Vorversuche vor dem Hauptlauf (je eine Episode, Aufgabe 0)

| Ausgeführte Schritte je Inferenz | Ergebnis | Episodendauer |
|---|---|---|
| 1 (Voreinstellung des Checkpoints; gleiche Aufgabe und gleicher Anfangszustand, Gruppe A des Hauptlaufs) | Erfolg in Schritt 161 | 7 min 35 s |
| 10 | Fehlschlag (280 Schritte) | 2 min 10 s |
| 50 | Fehlschlag (280 Schritte) | 1 min 07 s |

Mehr ausgeführte Schritte je Inferenz sind schneller, haben die Aufgabe in diesen Einzelversuchen aber nicht gelöst;
der Hauptlauf blieb deshalb bei der Voreinstellung des Checkpoints. Derselbe Vorversuch deckte einen Mangel der ersten
Gate-Fassung auf: Sie wies den normalen Greiferbefehl der Policy (−1,03) als außerhalb des Bereichs zurück, 163-mal in
einer einzigen fehlerfreien Episode. Die Bereichsprüfung wurde auf die oben beschriebene kalibrierte Grenze mit
Begrenzung umgestellt; `results/probes/` enthält die Daten von vor dieser Änderung.

## Dateien

| Pfad | Inhalt |
|---|---|
| `../run_vla_loop.py` | Das Messprogramm (Gruppen, Qwen-Aufruf, Gate, Fehlereinspeisung, Zeitmessung je Schritt). Fortsetzbar; schreibt jede Episode nach ihrem Ende auf die Platte. |
| `../analyze_results.py` | Berechnet jede Zahl dieses Berichts aus `results/full_run/results.jsonl` neu. `--check` prüft die Kernzahlen (läuft in der CI). |
| `../results/full_run/` | Vollständige Aufzeichnung je Episode (`results.jsonl`), Gruppenübersicht, Gate-Kalibrierung, Qwen-Anfragen und -Antworten mit Zeiten. |
| `../results/probes/` | Episoden der Vorversuche (erste Gate-Fassung). |
| `../results/logs/` | Konsolenprotokolle von Schnelltest, Vorversuch und Hauptlauf. |
| `../launch/` | Die Shell-Skripte, die die Umgebung in WSL2 aufgebaut und jeden Schritt gestartet haben. |
| `../figures/` | Der Test Phase für Phase als ein langes Bild, auf Englisch und auf Deutsch. |
| `../figures/real_pictures/` | Der Test in Bildern, mit echten Aufnahmen aus dem Simulator: [Deutsch](../figures/real_pictures/DE.md). |
| `../demo/` | Demovideo (95 Sekunden, 480p, ohne Ton) mit drei vollständigen Simulatoraufzeichnungen: [Deutsch](../demo/BotRanch_VLA_Test_Demo_480p_DE.mp4). |

Die Benutzeranfragen in `USER_REQUESTS` und ihre Kopien in den Protokollen sind Testeingaben und bewusst auf
Chinesisch belassen.

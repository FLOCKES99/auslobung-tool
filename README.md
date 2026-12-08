# Auslobung-Tool 0.1.0

Liest ein heruntergeladenes ZIP oder einen Wettbewerbsordner lokal ein, führt IFC-Teilmodelle zu einem IFC zusammen und legt benannte Exporte an. Das Profil enthält Dateinamen, Formate und gegebenenfalls die maximale Dateigröße.

## 1. Ordner prüfen

Voraussetzung ist Python 3.11 oder neuer. Der Scan funktioniert ohne Zusatzinstallation.

```sh
python3 auslobung.py "/Pfad/Auslobung.zip" --scan
```

Der Scan durchsucht auch Unterordner, listet erkannte Modelle und Dokumente und kennzeichnet bytegleiche IFC-Kopien. Verwende entweder das heruntergeladene ZIP oder den Pfad zum entpackten Ordner.

## 2. Abgabeprofil festlegen

Kopiere `profil.beispiel.json` zu `profil.json`. Setze die Dateinamen und Größenlimits aus der Auslobung ein. Das Format ergibt sich aus der Endung. `max_bytes` ist optional. Die Anforderung einer PDF-Auslobung muss vorerst manuell ins Profil übertragen werden.

- `.ifc` übernimmt das Gesamtmodell im Schema der Referenzdatei.
- `.glb`, `.obj` und `.stp` benötigen [IfcConvert](https://docs.ifcopenshell.org/ifcconvert.html) im Suchpfad. OBJ kann eine zusätzliche Materialdatei erzeugen. Das Größenlimit gilt pro angeforderter Hauptdatei.

## 3. Modell und Exporte erzeugen

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python auslobung.py "/Pfad/Auslobung.zip" --profil profil.json --ausgabe "/Pfad/Abgabe" \
  --referenz "Modelle/Gelaende.ifc" --lage-geprueft
```

Ersetze die Pfade und den Namen des Referenzmodells durch deine Werte. Der Scan zeigt den genauen Pfad für `--referenz` an. Bei nur einem IFC kannst du die letzten beiden Optionen weglassen. Prüfe bei mehreren Modellen zuerst Nullpunkt, Achsen und Höhenbezug im CAD oder IFC-Viewer. Verwende als Referenz das Modell, dessen Koordinaten und Einheiten den Bezug vorgeben.

Der Ausgabeordner muss neu sein und außerhalb des Wettbewerbsordners liegen. Das Tool schreibt zusätzlich einen Prüfbericht. Wenn ein angeforderter Export oder dessen Größenprüfung scheitert, wird kein fertiger Ausgabeordner angelegt.

## Beispiel und Test

Die beiden synthetischen IFC-Modelle unter `examples/` enthalten je eine Wand in demselben lokalen Koordinatensystem. Nach der Installation mit der virtuellen Umgebung kannst du sie zusammenführen.

```sh
.venv/bin/python auslobung.py examples --profil profil.beispiel.json --ausgabe Abgabe \
  --referenz Bestand.ifc --lage-geprueft
.venv/bin/python -m unittest discover -s tests
```

In `Abgabe` sollten ein IFC mit beiden Wänden und ein JSON-Prüfbericht entstehen. Auf Windows verwende `.venv/Scripts/python.exe` und schreibe den jeweiligen Befehl in eine Zeile. GitHub Actions führt den ZIP- und IFC-Test bei Pushes und Pull Requests aus.

## Unterstützte Eingaben

- IFC, IFCZIP und IFCXML, soweit von IfcOpenShell lesbar. Die Modelle eines Laufs müssen dasselbe IFC-Schema haben.
- Bei wiederholten Element-GUIDs bricht das Tool ab. Prüfe in diesem Fall, ob der Ordner verschiedene Modellstände enthält.
- Erkannte Formate wie DWG, 3DM, RVT oder SKP und verschachtelte Archive stoppen den Export, bis du sie entpackst, in IFC umwandelst oder ausdrücklich mit `--nur-ifc` auslässt.
- Das IFC-Zusammenführen kann mehrere Standorte, Gebäude oder Geschosse im selben Projekt erhalten. Prüfe auch die Lage und Geometrie visuell. Pläne, Layouts, Anonymisierung und Plattformeinreichung sind eigene Arbeitsschritte.

## Lizenz

MIT

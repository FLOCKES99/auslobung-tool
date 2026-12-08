"""Lokale Verarbeitung eines Wettbewerbsordners oder ZIP-Pakets."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

IFC = {".ifc", ".ifczip", ".ifcxml"}
OTHER_MODELS = {
    ".3dm", ".3ds", ".blend", ".dae", ".dgn", ".dwg", ".dxf", ".fbx", ".gdb",
    ".glb", ".gltf", ".kmz", ".las", ".laz", ".obj", ".pln", ".pla", ".ply",
    ".rvt", ".rfa", ".skp", ".stl", ".step", ".stp", ".usd", ".usdz", ".vwx",
}
EXPORTS = {".ifc", ".glb", ".obj", ".stp"}
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.[A-Za-z0-9]+")


@contextmanager
def input_folder(source):
    if source.is_dir():
        yield source
        return
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise ValueError("Bitte einen vorhandenen Ordner oder eine ZIP-Datei angeben.")
    with tempfile.TemporaryDirectory(prefix="auslobung-eingabe-") as temp, ZipFile(source) as archive:
        folder = Path(temp).resolve()
        for member in archive.infolist():
            path = PurePosixPath(member.filename)
            if (not path.parts or path.is_absolute() or ".." in path.parts
                    or "\\" in member.filename or ":" in member.filename):
                raise ValueError(f"Unzulässiger Pfad im ZIP: {member.filename}")
            if "__MACOSX" in path.parts or any(part.startswith(".") for part in path.parts):
                continue
            destination = folder.joinpath(*path.parts)
            if member.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as compressed, destination.open("xb") as extracted:
                    shutil.copyfileobj(compressed, extracted)
        yield folder


def files_in(folder):
    return sorted(
        p for p in folder.rglob("*")
        if p.is_file() and not p.is_symlink() and "__MACOSX" not in p.relative_to(folder).parts
        and not p.name.startswith(".")
    )


def load_profile(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"exports"}:
        raise ValueError('Das Profil benötigt genau das Feld "exports".')
    exports = data["exports"]
    if not isinstance(exports, list) or not exports:
        raise ValueError('"exports" muss eine Liste mit mindestens einem Ausgabeobjekt sein.')
    names = set()
    for entry in exports:
        if not isinstance(entry, dict) or not {"datei"} <= set(entry) <= {"datei", "max_bytes"}:
            raise ValueError('Jeder Export benötigt "datei" und optional "max_bytes".')
        name = entry["datei"]
        if not isinstance(name, str) or not FILE_NAME.fullmatch(name):
            raise ValueError("Exportname bitte ohne Pfad und mit Buchstaben, Ziffern, _ oder - angeben.")
        if Path(name).suffix not in EXPORTS or name.lower() in names:
            raise ValueError(f"Unbekanntes Format oder doppelter Dateiname: {name}")
        # Some Windows device names are invalid even with a file extension.
        if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", Path(name).stem, re.I):
            raise ValueError(f"Reservierter Dateiname: {name}")
        names.add(name.lower())
        if "max_bytes" in entry and (type(entry["max_bytes"]) is not int or entry["max_bytes"] < 1):
            raise ValueError('"max_bytes" muss eine positive ganze Zahl sein.')
    return exports


def discover(folder):
    models, unsupported, documents, duplicates = [], [], [], []
    seen = set()
    for path in files_in(folder):
        suffix = path.suffix.lower()
        if suffix in IFC:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").digest()
            if digest in seen:
                duplicates.append(path)
                continue
            seen.add(digest)
            models.append(path)
        elif suffix in OTHER_MODELS or suffix in {".zip", ".7z", ".rar"}:
            unsupported.append(path)
        elif suffix in {".pdf", ".docx", ".txt"}:
            documents.append(path)
    return models, unsupported, documents, duplicates


def merge_models(paths, destination):
    try:
        import ifcopenshell
        from ifcpatch.recipes.MergeProjects import Patcher
    except ImportError as exc:
        raise ValueError("IFC-Abhängigkeiten fehlen. Installiere sie gemäß README.") from exc

    base = None
    elements = set()
    for path in paths:
        model = ifcopenshell.open(str(path))
        if len(model.by_type("IfcProject")) != 1:
            raise ValueError(f"Erwartet genau ein IfcProject in {path.name}.")
        model_ids = {element.GlobalId for element in model.by_type("IfcElement") if element.GlobalId}
        overlap = elements & model_ids
        if overlap:
            raise ValueError(f"{path.name} enthält {len(overlap)} bereits vorhandene Element-GUIDs. "
                             "Prüfe, ob verschiedene Stände desselben Modells im Ordner liegen.")
        elements.update(model_ids)
        if base is None:
            base = model
            continue
        if model.schema_identifier != base.schema_identifier:
            raise ValueError(f"Unterschiedliche IFC-Schemata: {base.schema_identifier} und "
                             f"{model.schema_identifier} in {path.name}.")
        patcher = Patcher(base, filepaths=[model])
        patcher.patch()
        base = patcher.get_output()

    base.write(str(destination))
    written = ifcopenshell.open(str(destination))
    written_ids = {element.GlobalId for element in written.by_type("IfcElement") if element.GlobalId}
    if len(written.by_type("IfcProject")) != 1 or written_ids != elements:
        raise ValueError("Das zusammengeführte Modell hat die Prüfung der Element-GUIDs nicht bestanden.")
    return written.schema_identifier


def create_package(args, folder, paths, report):
    if not args.profil or not args.ausgabe:
        raise ValueError("Für den Export bitte --profil und --ausgabe angeben.")
    exports = load_profile(args.profil)
    if not paths:
        raise ValueError("Keine IFC-Datei gefunden.")
    if report["weitere_modelle_oder_archive"] and not args.nur_ifc:
        raise ValueError("Weitere Modellformate oder Archive gefunden. Entpacke oder konvertiere sie "
                         "oder bestätige mit --nur-ifc, dass sie für diesen Lauf ausgelassen werden.")
    if args.referenz:
        reference = (folder / args.referenz).resolve()
        if reference not in paths:
            raise ValueError("--referenz muss auf eines der gelisteten IFC-Modelle zeigen.")
        paths = [reference, *(path for path in paths if path != reference)]
    if len(paths) > 1 and not (args.referenz and args.lage_geprueft):
        raise ValueError("Mehrere Modelle: Referenzdatei mit --referenz setzen und nach Prüfung "
                         "von Nullpunkt, Achsen und Höhe --lage-geprueft angeben.")

    output = args.ausgabe.resolve()
    if output == folder or output.is_relative_to(folder) or output.exists():
        raise ValueError("Die Ausgabe muss ein neuer Ordner außerhalb des Eingabeordners sein.")
    converter = shutil.which("IfcConvert") if any(
        Path(item["datei"]).suffix != ".ifc" for item in exports
    ) else None
    if converter is None and any(Path(item["datei"]).suffix != ".ifc" for item in exports):
        raise ValueError("IfcConvert fehlt im PATH und wird für GLB, OBJ und STP benötigt.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".auslobung-", dir=output.parent) as temp:
        work = Path(temp)
        result = work / "abgabe"
        result.mkdir()
        merged = work / "gesamtmodell.ifc"
        report["ifc_schema"] = merge_models(paths, merged)
        report["referenz"] = paths[0].relative_to(folder).as_posix()
        report["exports"] = []
        for item in exports:
            target = result / item["datei"]
            if target.suffix == ".ifc":
                shutil.copyfile(merged, target)
            else:
                subprocess.run([converter, str(merged), str(target)], check=True,
                               stdout=sys.stderr, stderr=sys.stderr)
            size = target.stat().st_size
            if size == 0:
                raise ValueError(f"{target.name} wurde leer erzeugt.")
            if "max_bytes" in item and size > item["max_bytes"]:
                raise ValueError(f"{target.name} hat {size} Bytes und überschreitet das Limit "
                                 f"von {item['max_bytes']} Bytes.")
            report["exports"].append({"datei": target.name, "bytes": size})
        report["weitere_exportdateien"] = sorted(
            path.relative_to(result).as_posix() for path in files_in(result)
            if path.name not in {item["datei"] for item in exports}
        )
        report["hinweis"] = "Prüfe Modelllage, Geometrie und weitere Abgabevorgaben vor dem Einreichen."
        (result / "_pruefbericht.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        result.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eingabe", type=Path, help="Wettbewerbsordner oder ZIP-Datei")
    parser.add_argument("--scan", action="store_true", help="Nur gefundene Dateien auflisten")
    parser.add_argument("--profil", type=Path, help="JSON-Datei mit Exportvorgaben")
    parser.add_argument("--ausgabe", type=Path, help="Neuer Ordner für Exportdateien")
    parser.add_argument("--referenz", type=Path, help="Pfad zum Referenzmodell laut Scan")
    parser.add_argument("--lage-geprueft", action="store_true", help="Gemeinsame Modelllage bestätigt")
    parser.add_argument("--nur-ifc", action="store_true", help="Weitere Modellformate und Archive auslassen")
    args = parser.parse_args()
    try:
        with input_folder(args.eingabe.resolve()) as folder:
            models, unsupported, documents, duplicates = discover(folder)
            report = {
                "ifc_modelle": [p.relative_to(folder).as_posix() for p in models],
                "weitere_modelle_oder_archive": [p.relative_to(folder).as_posix() for p in unsupported],
                "dokumente": [p.relative_to(folder).as_posix() for p in documents],
                "identische_ifc_kopien": [p.relative_to(folder).as_posix() for p in duplicates],
            }
            if not args.scan:
                print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
                create_package(args, folder, models, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (BadZipFile, OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Fehler: {exc}\n")


if __name__ == "__main__":
    main()

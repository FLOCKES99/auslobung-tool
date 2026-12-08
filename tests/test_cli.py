import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*arguments):
    return subprocess.run(
        [sys.executable, str(ROOT / "auslobung.py"), *map(str, arguments)],
        capture_output=True, text=True, check=False,
    )


class CliTest(unittest.TestCase):
    def test_zip_to_combined_ifc(self):
        import ifcopenshell

        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            source = workspace / "Auslobung.zip"
            with ZipFile(source, "w") as archive:
                for model in (ROOT / "examples").glob("*.ifc"):
                    archive.write(model, f"Modelle/{model.name}")

            scan = run_cli(source, "--scan")
            self.assertEqual(scan.returncode, 0, scan.stderr)
            self.assertEqual(json.loads(scan.stdout)["ifc_modelle"],
                             ["Modelle/Bestand.ifc", "Modelle/Ergaenzung.ifc"])

            output = workspace / "Abgabe"
            result = run_cli(
                source, "--profil", ROOT / "profil.beispiel.json", "--ausgabe", output,
                "--referenz", "Modelle/Bestand.ifc", "--lage-geprueft",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            model = ifcopenshell.open(str(output / "Gesamtmodell.ifc"))
            self.assertEqual(len(model.by_type("IfcProject")), 1)
            self.assertEqual({wall.Name for wall in model.by_type("IfcWall")},
                             {"Wand Bestand", "Wand Ergaenzung"})
            report = json.loads((output / "_pruefbericht.json").read_text(encoding="utf-8"))
            self.assertEqual(report["referenz"], "Modelle/Bestand.ifc")

    def test_invalid_archive_path(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "Auslobung.zip"
            with ZipFile(source, "w") as archive:
                archive.writestr("../ausserhalb.ifc", "Test")
            result = run_cli(source, "--scan")
            self.assertEqual(result.returncode, 1)
            self.assertIn("Unzulässiger Pfad im ZIP", result.stderr)

import os
import ast
import unittest
from pathlib import Path
from unittest.mock import patch

from mpvpaper_engine import i18n
from mpvpaper_engine.config import load_config_data, serialize_v2


class TranslationTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("fr")

    def test_translates_common_navigation_and_settings(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("Bibliothèque"), "Library")
        self.assertEqual(i18n.tr("Réglages"), "Settings")
        self.assertEqual(i18n.tr("Écrans"), "Displays")

    def test_dynamic_error_and_status_prefixes_are_translated(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("Téléchargement impossible : réseau absent"), "Download failed: réseau absent")
        self.assertEqual(i18n.tr("4 résultats · 2 source(s) active(s)"), "4 results · 2 active source(s)")

    def test_french_keeps_source_text_and_unknown_messages_fall_back(self):
        i18n.set_language("fr")
        self.assertEqual(i18n.tr("Bibliothèque"), "Bibliothèque")
        self.assertEqual(i18n.tr("Message non catalogué"), "Message non catalogué")

    def test_system_language_and_unknown_values_are_safe(self):
        with patch.dict(os.environ, {"LANG": "fr_FR.UTF-8"}, clear=True):
            self.assertEqual(i18n.set_language("system"), "fr")
        with patch.dict(os.environ, {"LANG": "es_ES.UTF-8"}, clear=True):
            self.assertEqual(i18n.set_language("unknown"), "en")

    def test_translation_table_covers_primary_navigation(self):
        i18n.set_language("en")
        for source in ("Bibliothèque", "Découvrir", "Favoris", "Écrans", "Réglages"):
            with self.subTest(source=source):
                self.assertNotEqual(i18n.tr(source), source)

    def test_language_preference_survives_config_round_trip(self):
        config = load_config_data({"schema_version": 2, "ui": {"language": "en"}})
        restored = load_config_data(serialize_v2(config))
        self.assertEqual(restored.ui["language"], "en")

    def test_gui_static_french_strings_and_navigation_are_catalogued(self):
        gui_path = Path(__file__).parents[1] / "mpvpaper_engine" / "gui.py"
        tree = ast.parse(gui_path.read_text(encoding="utf-8"))
        missing = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                message = node.args[0].value
                if any(char in "éèêàùçôîûÉÈÀÇ’" for char in message) and message not in i18n._EN:
                    missing.add(message)
        self.assertEqual(missing, set())

        pages = next(node.value for node in tree.body
                     if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == "PAGES" for target in node.targets))
        page_labels = {entry.elts[1].value for entry in pages.elts}
        self.assertTrue(page_labels.issubset(i18n._EN.keys()))


if __name__ == "__main__":
    unittest.main()

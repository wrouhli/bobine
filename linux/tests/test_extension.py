#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests de l'extension Chromium (linux/extension).

Vérifie le manifeste, la syntaxe JavaScript, la page d'options et le
comportement du service worker via le harnais Node (sans navigateur).

Lancement (aucune dépendance à installer) :

    python3 -m unittest discover -s tests
"""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

EXTENSION = Path(__file__).resolve().parent.parent / "extension"
HARNAIS = Path(__file__).resolve().parent / "harnais_extension.js"


class Manifeste(unittest.TestCase):
    """Le manifeste MV3 et les fichiers qu'il déclare."""

    @classmethod
    def setUpClass(cls):
        cls.manifeste = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))

    def test_manifeste_v3(self):
        self.assertEqual(self.manifeste["manifest_version"], 3)
        self.assertEqual(self.manifeste["name"], "Envoyer à Bobine")
        self.assertRegex(self.manifeste["version"], r"^\d+\.\d+\.\d+$")
        self.assertLessEqual(len(self.manifeste["description"]), 132)

    def test_permissions(self):
        self.assertIn("activeTab", self.manifeste["permissions"])
        self.assertIn("storage", self.manifeste["permissions"])
        self.assertTrue(self.manifeste["host_permissions"])

    def test_fichiers_references_presents(self):
        self.assertTrue((EXTENSION / self.manifeste["background"]["service_worker"]).is_file())
        self.assertTrue((EXTENSION / self.manifeste["options_ui"]["page"]).is_file())
        icones = set(self.manifeste["icons"].values())
        icones |= set(self.manifeste["action"]["default_icon"].values())
        for nom in icones:
            chemin = EXTENSION / nom
            self.assertTrue(chemin.is_file(), nom)
            self.assertEqual(chemin.read_bytes()[:8], b"\x89PNG\r\n\x1a\n", nom)
            self.assertGreater(chemin.stat().st_size, 100, nom)

    def test_envoi_js_charge_par_le_worker(self):
        source = (EXTENSION / "background.js").read_text(encoding="utf-8")
        self.assertIn("importScripts('envoi.js')", source)


class PageOptions(unittest.TestCase):
    """La page d'options respecte la CSP MV3 : aucun script ni gestionnaire en ligne."""

    @classmethod
    def setUpClass(cls):
        cls.html = (EXTENSION / "options.html").read_text(encoding="utf-8")

    def test_scripts_externes_presents(self):
        sources = re.findall(r'<script[^>]*src="([^"]+)"', self.html)
        self.assertEqual(sources, ["envoi.js", "options.js"])
        for nom in sources:
            self.assertTrue((EXTENSION / nom).is_file(), nom)

    def test_aucun_script_en_ligne(self):
        self.assertNotRegex(self.html, r"<script(?![^>]*\bsrc=)")
        self.assertNotRegex(self.html, r"\son[a-z]+\s*=")

    def test_champs_du_formulaire(self):
        for identifiant in ("ligne", "connecter", "serveur", "jeton", "enregistrer", "tester", "etat"):
            self.assertIn('id="%s"' % identifiant, self.html)

    def test_ligne_de_couplage_et_connecter_en_premier(self):
        self.assertIn("Ligne de couplage", self.html)
        self.assertIn(">Connecter<", self.html)
        self.assertLess(self.html.index('id="ligne"'), self.html.index('id="reglages"'))
        self.assertLess(self.html.index('id="connecter"'), self.html.index('id="reglages"'))

    def test_reglages_manuels_repliables(self):
        self.assertRegex(self.html, r'<details id="reglages">\s*<summary>Réglages manuels</summary>')
        details = self.html[self.html.index('<details id="reglages">'):self.html.index("</details>")]
        for identifiant in ("serveur", "jeton", "enregistrer", "tester"):
            self.assertIn('id="%s"' % identifiant, details)


class SyntaxeJavaScript(unittest.TestCase):
    """node --check sur chaque fichier JavaScript, si node est disponible."""

    def test_syntaxe(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent")
        for nom in ("envoi.js", "background.js", "options.js"):
            resultat = subprocess.run(
                [node, "--check", str(EXTENSION / nom)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(resultat.returncode, 0, "%s : %s" % (nom, resultat.stderr))


class ServiceWorker(unittest.TestCase):
    """Le harnais Node simule chrome et fetch et exerce background.js."""

    def test_harnais(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent")
        resultat = subprocess.run(
            [node, str(HARNAIS)], capture_output=True, text=True, timeout=60)
        sortie = resultat.stdout.strip()
        self.assertTrue(sortie, "sortie vide, stderr : %s" % resultat.stderr)
        rapport = json.loads(sortie)
        self.assertEqual(rapport["echecs"], [])
        self.assertEqual(rapport["reussis"], rapport["total"])
        self.assertGreaterEqual(rapport["total"], 20)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)


if __name__ == "__main__":
    unittest.main()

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
MESSAGES = {langue: json.loads((EXTENSION / "_locales" / langue / "messages.json").read_text(encoding="utf-8"))
            for langue in ("en", "fr")}
FRANCAIS = re.compile(r"[àâçéèêëîïôûùüœ]|\b(le|la|les|des|du|une|pas|est|pour|dans|ton|ta|tes|sur|ou|et|colle|clique)\b",
                      re.IGNORECASE)


def cles_utilisees():
    """Clés de messages appelées par le manifeste, la page d'options et les scripts."""
    manifeste = (EXTENSION / "manifest.json").read_text(encoding="utf-8")
    html = (EXTENSION / "options.html").read_text(encoding="utf-8")
    js = "".join((EXTENSION / nom).read_text(encoding="utf-8") for nom in ("envoi.js", "background.js", "options.js"))
    cles = set(re.findall(r"__MSG_(\w+)__", manifeste))
    cles |= set(re.findall(r'data-i18n(?:-placeholder)?="(\w+)"', html))
    cles |= set(re.findall(r"traduire\('(\w+)'", js))
    return cles


class Manifeste(unittest.TestCase):
    """Le manifeste MV3 et les fichiers qu'il déclare."""

    @classmethod
    def setUpClass(cls):
        cls.manifeste = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))

    def test_manifeste_v3(self):
        self.assertEqual(self.manifeste["manifest_version"], 3)
        self.assertRegex(self.manifeste["version"], r"^\d+\.\d+\.\d+$")

    def test_manifeste_localise_anglais_par_defaut(self):
        self.assertEqual(self.manifeste["default_locale"], "en")
        self.assertEqual(self.manifeste["name"], "__MSG_nom__")
        self.assertEqual(self.manifeste["description"], "__MSG_description__")
        self.assertEqual(self.manifeste["action"]["default_title"], "__MSG_nom__")
        self.assertEqual(MESSAGES["en"]["nom"]["message"], "Send to Bobine")
        self.assertEqual(MESSAGES["fr"]["nom"]["message"], "Envoyer à Bobine")
        for langue in ("en", "fr"):
            self.assertLessEqual(len(MESSAGES[langue]["nom"]["message"]), 45)
            self.assertLessEqual(len(MESSAGES[langue]["description"]["message"]), 132)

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
        self.assertIn("Pairing line", self.html)
        self.assertIn(">Connect<", self.html)
        self.assertLess(self.html.index('id="ligne"'), self.html.index('id="reglages"'))
        self.assertLess(self.html.index('id="connecter"'), self.html.index('id="reglages"'))

    def test_reglages_manuels_repliables(self):
        self.assertRegex(self.html, r'<details id="reglages">\s*<summary data-i18n="reglages_manuels">Manual settings</summary>')
        details = self.html[self.html.index('<details id="reglages">'):self.html.index("</details>")]
        for identifiant in ("serveur", "jeton", "enregistrer", "tester"):
            self.assertIn('id="%s"' % identifiant, details)


    def test_anglais_ecrit_dans_la_page_sert_de_repli(self):
        """Sans chrome.i18n, la page reste en anglais : le texte en dur égale le message « en »."""
        for cle, texte in re.findall(r'data-i18n="(\w+)"[^>]*>([^<]*)<', self.html):
            self.assertEqual(texte, MESSAGES["en"][cle]["message"], cle)
        for cle, texte in re.findall(r'data-i18n-placeholder="(\w+)" placeholder="([^"]*)"', self.html):
            self.assertEqual(texte, MESSAGES["en"][cle]["message"], cle)
        self.assertIn('<html lang="en">', self.html)
        self.assertNotRegex(self.html, FRANCAIS)


class Locales(unittest.TestCase):
    """_locales/en et _locales/fr : mêmes clés, aucune clé orpheline ou manquante."""

    def test_memes_cles(self):
        self.assertEqual(set(MESSAGES["en"]), set(MESSAGES["fr"]))

    def test_memes_marqueurs(self):
        for cle in MESSAGES["en"]:
            self.assertEqual(MESSAGES["en"][cle].get("placeholders", {}).keys(),
                             MESSAGES["fr"][cle].get("placeholders", {}).keys(), cle)

    def test_cles_utilisees_definies(self):
        manquantes = cles_utilisees() - set(MESSAGES["en"])
        self.assertEqual(manquantes, set())

    def test_aucune_cle_inutilisee(self):
        self.assertEqual(set(MESSAGES["en"]) - cles_utilisees(), set())

    def test_anglais_sans_francais(self):
        for cle, entree in MESSAGES["en"].items():
            self.assertNotRegex(entree["message"], FRANCAIS, cle)

    def test_francais_reste_francais(self):
        for cle in ("nom", "connecte_a", "jeton_refuse", "serveur_injoignable", "connecter", "reglages_manuels"):
            self.assertNotEqual(MESSAGES["fr"][cle]["message"], MESSAGES["en"][cle]["message"], cle)
        self.assertEqual(MESSAGES["fr"]["jeton_refuse"]["message"], "Jeton refusé par le serveur")
        self.assertEqual(MESSAGES["fr"]["serveur_injoignable"]["message"], "Serveur injoignable")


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

    def lancer(self, langue):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent")
        resultat = subprocess.run(
            [node, str(HARNAIS), langue], capture_output=True, text=True, timeout=60)
        sortie = resultat.stdout.strip()
        self.assertTrue(sortie, "sortie vide, stderr : %s" % resultat.stderr)
        rapport = json.loads(sortie)
        self.assertEqual(rapport["echecs"], [])
        self.assertEqual(rapport["reussis"], rapport["total"])
        self.assertGreaterEqual(rapport["total"], 20)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_harnais_navigateur_en_francais(self):
        self.lancer("fr")

    def test_harnais_navigateur_en_anglais(self):
        self.lancer("en")

    def test_harnais_langue_inconnue_retombe_sur_l_anglais(self):
        self.lancer("de")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests des scripts shell — lecture de config.env sans l'exécuter.

Lancement (aucune dépendance à installer, bash requis) :

    python3 -m unittest discover -s tests
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SCRIPT = next((RACINE / nom for nom in ("watch.sh", "watch-linux.sh")
               if (RACINE / nom).is_file()), None)


@unittest.skipIf(SCRIPT is None or shutil.which("bash") is None, "bash ou script absent")
class LectureConfig(unittest.TestCase):
    """lire_config_env : les valeurs sont lues, jamais exécutées."""

    def _fonction(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        trouve = re.search(r"^lire_config_env\(\) \{.*?^\}\n", texte, re.S | re.M)
        self.assertIsNotNone(trouve, "fonction lire_config_env introuvable")
        return trouve.group(0)

    def test_valeurs_lues_sans_execution(self):
        with tempfile.TemporaryDirectory() as dossier:
            temoin = Path(dossier) / "execute"
            config = Path(dossier) / "config.env"
            config.write_text(
                "# commentaire\n"
                "NOM=Ma Bobine\n"
                'VAULT="$HOME/Mon Bobine"\n'
                "COOKIES=chrome   # navigateur\n"
                "NOTIF_CMD='curl -d \"$NOTIF_MESSAGE\" https://ntfy.sh/x'\n"
                "INBOX=$(touch " + str(temoin) + ")\n"
                "PATH=/nulle-part\n", encoding="utf-8")
            code = (self._fonction()
                    + 'HOME=/maison; lire_config_env "' + str(config) + '" VAULT INBOX COOKIES NOM NOTIF_CMD\n'
                    + 'printf "%s|%s|%s|%s|%s|%s" "$NOM" "$VAULT" "$COOKIES" "$NOTIF_CMD" "$INBOX" "$PATH"\n')
            sortie = subprocess.run(["bash", "-c", code], capture_output=True, text=True).stdout
            self.assertFalse(temoin.exists(), "une valeur a été exécutée")
        nom, vault, cookies, notif, inbox, chemin = sortie.split("|")
        self.assertEqual(nom, "Ma Bobine")
        self.assertEqual(vault, "/maison/Mon Bobine")
        self.assertEqual(cookies, "chrome")
        self.assertEqual(notif, 'curl -d "$NOTIF_MESSAGE" https://ntfy.sh/x')
        self.assertEqual(inbox, "$(touch " + str(Path(dossier) / "execute") + ")")
        self.assertNotEqual(chemin, "/nulle-part")


@unittest.skipIf(shutil.which("bash") is None, "bash absent")
class LangueDesScripts(unittest.TestCase):
    """T « texte fr » « texte en » : anglais par défaut, français par LANGUE_INTERFACE."""

    def _t(self, env=None, config=None):
        with tempfile.TemporaryDirectory() as dossier:
            dossier = Path(dossier)
            shutil.copy2(RACINE / "page-locale.sh", dossier / "page-locale.sh")
            if config is not None:
                (dossier / "config.env").write_text(config, encoding="utf-8")
            base = {cle: valeur for cle, valeur in os.environ.items() if cle != "LANGUE_INTERFACE"}
            base.update(env or {})
            resultat = subprocess.run(
                [shutil.which("bash"), "-c", 'SCRIPT_DIR="$1"; . "$1/page-locale.sh"; T "bonjour" "hello"', "_", str(dossier)],
                capture_output=True, text=True, env=base, timeout=20)
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            return resultat.stdout

    def test_defaut_anglais(self):
        self.assertEqual(self._t(), "hello")
        self.assertEqual(self._t(config="NOM=Bobine\n"), "hello")

    def test_francais_par_config_env_ou_environnement(self):
        self.assertEqual(self._t(config="LANGUE_INTERFACE=fr\n"), "bonjour")
        self.assertEqual(self._t(env={"LANGUE_INTERFACE": "fr"}), "bonjour")

    def test_l_environnement_prime_sur_config_env(self):
        self.assertEqual(self._t(env={"LANGUE_INTERFACE": "en"}, config="LANGUE_INTERFACE=fr\n"), "hello")

    def test_scripts_sans_page_locale_parlent_quand_meme(self):
        """Sans page-locale.sh, les scripts Demander l'annoncent dans la langue (environnement, config.env)."""
        for nom in ("activer-demander.sh", "desactiver-demander.sh"):
            with tempfile.TemporaryDirectory() as dossier:
                dossier = Path(dossier)
                shutil.copy2(RACINE / nom, dossier / nom)
                for env, attendu in (({}, "page-locale.sh is missing from this folder"),
                                     ({"LANGUE_INTERFACE": "fr"}, "Il manque le fichier page-locale.sh")):
                    base = {cle: valeur for cle, valeur in os.environ.items() if cle != "LANGUE_INTERFACE"}
                    base.update(env)
                    resultat = subprocess.run([shutil.which("bash"), str(dossier / nom)], capture_output=True,
                                              text=True, env=base, timeout=20)
                    self.assertEqual(resultat.returncode, 1, nom)
                    self.assertIn(attendu, resultat.stdout, nom)
                (dossier / "config.env").write_text("LANGUE_INTERFACE=fr\n", encoding="utf-8")
                base = {cle: valeur for cle, valeur in os.environ.items() if cle != "LANGUE_INTERFACE"}
                resultat = subprocess.run([shutil.which("bash"), str(dossier / nom)], capture_output=True,
                                          text=True, env=base, timeout=20)
                self.assertIn("Il manque le fichier page-locale.sh", resultat.stdout, nom)

    def test_scripts_modifies_sont_syntaxiquement_valides(self):
        noms = ["desinstaller.sh", "desinstaller-linux.sh", "watch.sh", "watch-linux.sh", "activer-page-web.sh",
                "activer-demander.sh", "desactiver-demander.sh", "ouvrir-ma-page.sh"]
        for nom in noms:
            chemin = RACINE / nom
            if chemin.is_file():
                resultat = subprocess.run([shutil.which("bash"), "-n", str(chemin)], capture_output=True, text=True)
                self.assertEqual(resultat.returncode, 0, nom + " : " + resultat.stderr)


if __name__ == "__main__":
    unittest.main()

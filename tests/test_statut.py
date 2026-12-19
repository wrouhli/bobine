#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests de statut.py : l'état du vault en lecture seule.

Lancement (aucune dépendance à installer) :

    python3 -m unittest discover -s tests
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.dont_write_bytecode = True

import statut  # noqa: E402

INDEX = """# Index

### Première vidéo
- lien : https://exemple.org/a
- auteur : Ana
- thèmes : cuisine
- contenu : Un vrai résumé.

### Deuxième vidéo
- lien : https://exemple.org/b
- contenu : (résumé en attente : ta vidéo est enregistrée ; Bobine réessaiera automatiquement)

### Troisième vidéo
- lien : https://exemple.org/c
- contenu : (résumé en attente : ta vidéo est enregistrée ; le résumé est facultatif)
"""

JOURNAL = """{
  "https://exemple.org/push/SECRETJETON": {"statut": "echec", "erreur": "HTTP 403 sur https://h/push/SECRETJETON?token=abc123 fin", "tentatives": 2, "essai_le": "2026-12-18"},
  "https://exemple.org/ok": {"statut": "ok", "fiche": "yt_ok"},
  "https://exemple.org/e1": {"statut": "echec", "erreur": "premier", "tentatives": 1, "essai_le": "2026-12-01"},
  "https://exemple.org/e2": {"statut": "echec", "erreur": "deuxième", "tentatives": 1, "essai_le": "2026-12-02"},
  "https://exemple.org/e3": {"statut": "echec", "erreur": "troisième", "tentatives": 1, "essai_le": "2026-12-03"},
  "https://exemple.org/e4": {"statut": "echec", "erreur": "quatrième", "tentatives": 1, "essai_le": "2026-12-04"},
  "https://exemple.org/e5": {"statut": "echec", "erreur": "cinquième " , "tentatives": 1, "essai_le": "2026-12-05"}
}
"""

MAINTENANT = datetime(2026, 12, 19, 10, 30, 0)


def vault_de_test(dossier, *, config="", index=INDEX, journal=JOURNAL, log=True):
    vault = Path(dossier)
    (vault / "config.env").write_text(config, encoding="utf-8")
    if index is not None:
        (vault / "index.md").write_text(index, encoding="utf-8")
    if journal is not None:
        (vault / "journal.json").write_text(journal, encoding="utf-8")
    if log:
        (vault / "logs").mkdir()
        (vault / "logs" / "watch.log").write_text(
            "---- 2026-12-19 09:45:00 \u2014 réveil (essais aujourd'hui : 0/50)\nrien\n"
            "---- 2026-12-19 10:15:02 \u2014 réveil (essais aujourd'hui : 1/50)\nfin\n",
            encoding="utf-8")
    return vault


def instantane(vault):
    """Chemin, taille, date de modification et contenu de tout ce que contient le dossier."""
    etat = {}
    for chemin in sorted(Path(vault).rglob("*")):
        info = chemin.stat()
        contenu = chemin.read_bytes() if chemin.is_file() else None
        etat[str(chemin)] = (info.st_size, info.st_mtime_ns, contenu)
    return etat


def faux_executeur(reponses):
    """Un exécuteur de commandes : {préfixe de commande: (code, sortie)}, sinon absent."""
    appels = []

    def executeur(commande):
        appels.append(commande)
        for prefixe, reponse in reponses.items():
            if " ".join(commande).startswith(prefixe):
                return reponse
        return None, ""

    executeur.appels = appels
    return executeur


def rapport(vault, cfg, langue="fr", plateforme="linux", executeur=None, home=None):
    return "\n".join(statut.construire_rapport(
        Path(vault), RACINE, cfg, langue, plateforme,
        executeur or faux_executeur({}), home or vault, MAINTENANT))


class LectureSeule(unittest.TestCase):
    def test_rien_n_est_cree_ni_modifie_dans_le_vault(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier, config="NOM=Ma Bobine\nLANGUE_INTERFACE=fr\n")
            avant = instantane(vault)
            for langue in ("fr", "en"):
                res = subprocess.run(
                    [sys.executable, str(RACINE / "statut.py"), "--vault", str(vault)],
                    capture_output=True, text=True, check=False,
                    env={**os.environ, "LANGUE_INTERFACE": langue})
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue(res.stdout.strip())
            self.assertEqual(instantane(vault), avant)

    def test_vault_sans_logs_ne_cree_pas_logs(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier, log=False)
            avant = instantane(vault)
            rapport(vault, {})
            self.assertEqual(instantane(vault), avant)
            self.assertFalse((vault / "logs").exists())

    def test_aucun_pycache_quand_le_vault_est_le_dossier_du_script(self):
        # Le vrai cas : statut.sh est lancé depuis le vault, donc les modules
        # importés (enrichir, ingest) ne doivent y laisser aucun __pycache__.
        with tempfile.TemporaryDirectory() as dossier:
            for nom in ("statut.py", "enrichir.py", "ingest.py"):
                shutil.copy(RACINE / nom, Path(dossier) / nom)
            avant = instantane(dossier)
            res = subprocess.run([sys.executable, str(Path(dossier) / "statut.py")],
                                 capture_output=True, text=True, check=False,
                                 env={k: v for k, v in os.environ.items()
                                      if k != "PYTHONDONTWRITEBYTECODE"})
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(instantane(dossier), avant)
            self.assertFalse((Path(dossier) / "__pycache__").exists())


class Compteurs(unittest.TestCase):
    def test_fiches_indexees_et_resumes_en_attente(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            self.assertEqual(statut.lire_index(vault / "index.md"), (3, 2))
            texte = rapport(vault, {})
            self.assertRegex(texte, r"Fiches indexées\s+3")
            self.assertRegex(texte, r"Résumés en attente\s+2")

    def test_le_marqueur_ailleurs_que_dans_le_contenu_ne_compte_pas(self):
        with tempfile.TemporaryDirectory() as dossier:
            index = ("### Vidéo (résumé en attente) dans le titre\n"
                     "- lien : https://exemple.org/a\n"
                     "- contenu : Résumé fini, qui cite (résumé en attente plus loin.\n")
            vault = vault_de_test(dossier, index=index)
            self.assertEqual(statut.lire_index(vault / "index.md"), (1, 0))

    def test_derniere_releve(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            self.assertEqual(statut.derniere_releve(vault / "logs" / "watch.log"),
                             "2026-12-19 10:15:02")
            self.assertIn("2026-12-19 10:15:02 (il y a 14 min)", rapport(vault, {}))
            self.assertIn("2026-12-19 10:15:02 (14 min ago)", rapport(vault, {}, "en"))

    def test_chemins_affiches(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            texte = rapport(vault, {})
            self.assertIn(str(vault / "logs" / "watch.log"), texte)
            self.assertIn(str(vault / "index.md"), texte)


class Echecs(unittest.TestCase):
    def test_cinq_plus_recents_et_total(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            total, derniers, lisible = statut.lire_echecs(vault / "journal.json")
            self.assertTrue(lisible)
            self.assertEqual(total, 6)
            self.assertEqual(len(derniers), 5)
            self.assertEqual([e["jour"] for e in derniers],
                             ["2026-12-18", "2026-12-05", "2026-12-04", "2026-12-03", "2026-12-02"])
            texte = rapport(vault, {})
            self.assertIn("6 au total, les 5 plus récents", texte)
            self.assertNotIn("premier", texte)

    def test_jetons_masques_dans_le_lien_et_le_message(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            for langue in ("fr", "en"):
                texte = rapport(vault, {}, langue)
                self.assertNotIn("SECRETJETON", texte)
                self.assertNotIn("abc123", texte)
                self.assertIn("/push/***", texte)
                self.assertIn("token=***", texte)

    def test_message_tronque_sur_une_ligne(self):
        with tempfile.TemporaryDirectory() as dossier:
            long = "mot " * 100 + "\nsuite"
            journal = ('{"https://exemple.org/x": {"statut": "echec", "erreur": %s, '
                       '"essai_le": "2026-12-18"}}' % json.dumps(long))
            vault = vault_de_test(dossier, journal=journal)
            lignes = rapport(vault, {}).splitlines()
            message = next(ligne for ligne in lignes if ligne.startswith("      mot"))
            self.assertLessEqual(len(message.strip()), statut.LARGEUR_MESSAGE)
            self.assertTrue(message.endswith("…"))

    def test_journal_illisible_ne_plante_pas_et_n_est_pas_touche(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier, journal="{ pas du json")
            avant = instantane(vault)
            self.assertIn("journal.json illisible", rapport(vault, {}))
            self.assertEqual(instantane(vault), avant)


class Cle(unittest.TestCase):
    def test_presence_sans_valeur(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            for langue, mot in (("fr", "présente"), ("en", "present")):
                texte = rapport(vault, {"DEEPSEEK_API_KEY": "sk-VALEURSECRETE"}, langue)
                self.assertIn(mot, texte)
                self.assertNotIn("VALEURSECRETE", texte)
            self.assertIn("absente", rapport(vault, {}))
            self.assertIn("absent", rapport(vault, {}, "en"))

    def test_cle_generique(self):
        self.assertTrue(statut.a_une_cle({"API_KEY": "k", "API_BASE_URL": "https://h"}))
        self.assertFalse(statut.a_une_cle({"NOM": "x"}))


class Reveil(unittest.TestCase):
    def phrase(self, plateforme, reponses, home, langue="fr", script_dir=RACINE):
        etat, detail = statut.etat_reveil(plateforme, faux_executeur(reponses), home, script_dir)
        return etat, statut.phrase_reveil(plateforme, etat, detail, langue)

    def test_launchd_actif(self):
        with tempfile.TemporaryDirectory() as home:
            etat, texte = self.phrase("darwin", {"launchctl print": (0, "state = waiting")}, home)
            self.assertEqual(etat, "actif")
            self.assertIn("actif (launchd, com.bobine.watch)", texte)

    def test_launchd_ancien_macos_via_list(self):
        with tempfile.TemporaryDirectory() as home:
            etat, _ = self.phrase("darwin", {"launchctl print": (113, ""),
                                             "launchctl list": (0, "{}")}, home)
            self.assertEqual(etat, "actif")

    def test_launchd_absent_et_inactif(self):
        with tempfile.TemporaryDirectory() as home:
            reponses = {"launchctl": (113, "")}
            etat, texte = self.phrase("darwin", reponses, home, "en")
            self.assertEqual((etat, texte), ("absent", "not installed"))
            plist = Path(home) / "Library" / "LaunchAgents" / "com.bobine.watch.plist"
            plist.parent.mkdir(parents=True)
            plist.write_text("plist", encoding="utf-8")
            etat, texte = self.phrase("darwin", reponses, home)
            self.assertEqual(etat, "inactif")
            self.assertIn("inactif", texte)

    def test_launchctl_introuvable(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(self.phrase("darwin", {}, home)[0], "absent")

    def test_launchd_d_un_autre_dossier(self):
        with tempfile.TemporaryDirectory() as home:
            plist = Path(home) / "Library" / "LaunchAgents" / "com.bobine.watch.plist"
            plist.parent.mkdir(parents=True)
            plist.write_text("<string>/ailleurs/watch.sh</string>", encoding="utf-8")
            etat, _ = self.phrase("darwin", {"launchctl print": (0, "")}, home)
            self.assertEqual(etat, "autre")

    def test_systemd_actif_avec_surveillance(self):
        with tempfile.TemporaryDirectory() as home:
            reponses = {"systemctl --user is-active bobine-watch.timer": (0, "active\n"),
                        "systemctl --user is-active bobine-watch.path": (0, "active\n")}
            etat, texte = self.phrase("linux", reponses, home)
            self.assertEqual(etat, "actif")
            self.assertIn("actif (systemd, minuteur toutes les 15 min)", texte)
            self.assertIn("surveillance de la boîte de liens active", texte)
            _, texte_en = self.phrase("linux", reponses, home, "en")
            self.assertIn("active (systemd, timer every 15 min)", texte_en)

    def test_systemd_inactif(self):
        with tempfile.TemporaryDirectory() as home:
            unites = Path(home) / ".config" / "systemd" / "user"
            unites.mkdir(parents=True)
            (unites / "bobine-watch.timer").write_text("[Timer]\n", encoding="utf-8")
            reponses = {"systemctl": (3, "inactive\n")}
            etat, texte = self.phrase("linux", reponses, home)
            self.assertEqual(etat, "inactif")
            self.assertIn("inactif", texte)

    def test_systemd_absent_sans_cron(self):
        with tempfile.TemporaryDirectory() as home:
            reponses = {"systemctl": (4, "inactive\n"), "crontab": (1, "")}
            etat, texte = self.phrase("linux", reponses, home, "en")
            self.assertEqual((etat, texte), ("absent", "not installed"))
            self.assertEqual(self.phrase("linux", {}, home)[0], "absent")

    def test_systemd_d_un_autre_dossier(self):
        with tempfile.TemporaryDirectory() as home:
            unites = Path(home) / ".config" / "systemd" / "user"
            unites.mkdir(parents=True)
            (unites / "bobine-watch.service").write_text(
                'ExecStart=/bin/bash "/ailleurs/watch-linux.sh"\n', encoding="utf-8")
            etat, _ = self.phrase("linux", {"systemctl": (0, "active\n")}, home)
            self.assertEqual(etat, "autre")

    def test_cron_toutes_les_15_minutes(self):
        with tempfile.TemporaryDirectory() as home:
            cron = (f"# rien\n*/15 * * * * /bin/bash {RACINE}/watch-linux.sh >/dev/null 2>&1\n")
            reponses = {"systemctl": (4, "inactive\n"), "crontab -l": (0, cron)}
            etat, texte = self.phrase("linux", reponses, home)
            self.assertEqual(etat, "cron")
            self.assertEqual(texte, "actif (cron, toutes les 15 min)")
            _, texte_en = self.phrase("linux", reponses, home, "en")
            self.assertEqual(texte_en, "active (cron, every 15 min)")

    def test_cron_commente_ou_d_un_autre_dossier_ignore(self):
        with tempfile.TemporaryDirectory() as home:
            cron = (f"#*/15 * * * * /bin/bash {RACINE}/watch-linux.sh\n"
                    "*/15 * * * * /bin/bash /ailleurs/watch-linux.sh\n")
            reponses = {"systemctl": (4, "inactive\n"), "crontab -l": (0, cron)}
            self.assertEqual(self.phrase("linux", reponses, home)[0], "absent")

    def test_commande_lente_ou_absente_toleree(self):
        # Le vrai exécuteur : commande inexistante → (None, "") sans exception.
        self.assertEqual(statut.executer(["commande-bobine-inexistante"]), (None, ""))

    def test_plateforme_inconnue(self):
        with tempfile.TemporaryDirectory() as home:
            etat, texte = self.phrase("win32", {}, home, "en")
            self.assertEqual(etat, "inconnu")
            self.assertIn("unknown", texte)


class Langue(unittest.TestCase):
    def test_sortie_francaise_et_anglaise(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier)
            cfg = {"NOM": "Ma Bobine"}
            reponses = {"systemctl --user is-active bobine-watch.timer": (0, "active\n")}
            francais = rapport(vault, cfg, "fr", executeur=faux_executeur(reponses))
            anglais = rapport(vault, cfg, "en", executeur=faux_executeur(reponses))
            for mot in ("état du vault", "Dernière relève", "Fiches indexées",
                        "Résumés en attente", "Échecs récents", "Fichiers"):
                self.assertIn(mot, francais)
            for mot in ("vault status", "Last run", "Indexed cards",
                        "Summaries pending", "Recent failures", "Files"):
                self.assertIn(mot, anglais)
            self.assertIn("Ma Bobine", francais)
            self.assertIn("Ma Bobine", anglais)

    def test_toutes_les_phrases_existent_dans_les_deux_langues(self):
        for cle, (francais, anglais) in statut.TEXTES.items():
            self.assertTrue(francais and anglais, cle)

    def test_choix_de_la_langue(self):
        self.assertEqual(statut.choisir_langue({}, {}), "en")
        self.assertEqual(statut.choisir_langue({"LANGUE_INTERFACE": "fr"}, {}), "fr")
        self.assertEqual(statut.choisir_langue({"LANGUE_INTERFACE": "fr"},
                                               {"LANGUE_INTERFACE": "en"}), "en")
        self.assertEqual(statut.choisir_langue({"LANGUE_INTERFACE": "de"}, {}), "en")

    def test_config_lue_sans_etre_executee(self):
        with tempfile.TemporaryDirectory() as dossier:
            vault = vault_de_test(dossier, config="NOM=Ma $(touch execute) Bobine\n")
            cfg = statut.charger_config(vault)
            self.assertEqual(cfg["NOM"], "Ma $(touch execute) Bobine")
            self.assertFalse((vault / "execute").exists())


class VaultVide(unittest.TestCase):
    def test_installation_fraiche(self):
        with tempfile.TemporaryDirectory() as dossier:
            for langue, attendu in (("fr", ("aucune fiche", "aucune relève", "aucun")),
                                    ("en", ("no cards", "no run yet", "none"))):
                texte = rapport(dossier, {}, langue)
                for morceau in attendu:
                    self.assertIn(morceau, texte)
                self.assertIn("(absent)" if langue == "fr" else "(missing)", texte)
            self.assertEqual(list(Path(dossier).iterdir()), [])

    def test_code_de_sortie_zero_et_vault_introuvable(self):
        with tempfile.TemporaryDirectory() as dossier:
            sortie = io.StringIO()
            with contextlib.redirect_stdout(sortie):
                self.assertEqual(statut.main(["--vault", dossier],
                                             executeur=faux_executeur({}), plateforme="linux",
                                             home=dossier, maintenant=MAINTENANT), 0)
            self.assertIn("Bobine", sortie.getvalue())
            erreur = io.StringIO()
            with contextlib.redirect_stderr(erreur):
                self.assertEqual(statut.main(["--vault", str(Path(dossier) / "nulle-part")]), 2)
            self.assertIn("nulle-part", erreur.getvalue())


if __name__ == "__main__":
    unittest.main()

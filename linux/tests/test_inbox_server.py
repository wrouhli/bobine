#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests de inbox_server.py — extraction des liens et ajout à la boîte.

Lancement (aucune dépendance à installer) :

    python3 -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import inbox_server  # noqa: E402


_LANGUE_AVANT = None


def setUpModule():
    """Ces tests vérifient les textes français : le défaut est l'anglais, on pose fr.
    (Pas de mock.patch.start() : mock.patch.stopall() des tests l'annulerait.)"""
    global _LANGUE_AVANT
    _LANGUE_AVANT = os.environ.get("LANGUE_INTERFACE")
    os.environ["LANGUE_INTERFACE"] = "fr"


def tearDownModule():
    if _LANGUE_AVANT is None:
        os.environ.pop("LANGUE_INTERFACE", None)
    else:
        os.environ["LANGUE_INTERFACE"] = _LANGUE_AVANT


class LiensDuCorps(unittest.TestCase):
    """liens_du_corps : extraction + dédoublonnage des liens reconnus."""

    def test_extrait_et_dedoublonne(self):
        corps = ("regarde https://www.instagram.com/reel/AAA111/ puis "
                 "https://youtu.be/BBB222?t=1 et encore "
                 "https://www.instagram.com/reel/AAA111/ !")
        self.assertEqual(
            inbox_server.liens_du_corps(corps),
            ["https://www.instagram.com/reel/AAA111/",
             "https://youtu.be/BBB222?t=1"])

    def test_aucun_lien(self):
        self.assertEqual(inbox_server.liens_du_corps("bonjour, rien ici"), [])

    def test_supprime_ponctuation_finale(self):
        self.assertEqual(
            inbox_server.liens_du_corps("vois https://youtu.be/BBB222."),
            ["https://youtu.be/BBB222"])


class AjoutBoite(unittest.TestCase):
    """ajouter_a_la_boite : ajout seul, création des dossiers manquants."""

    def test_ajoute_en_ajout_seul(self):
        with tempfile.TemporaryDirectory() as dossier:
            boite = Path(dossier) / "sous" / "inbox.txt"
            nombre = inbox_server.ajouter_a_la_boite(boite, ["https://youtu.be/BBB222?t=1"])
            self.assertEqual(nombre, 1)
            inbox_server.ajouter_a_la_boite(boite, ["https://www.instagram.com/reel/AAA111/"])
            self.assertEqual(
                boite.read_text(encoding="utf-8"),
                "https://youtu.be/BBB222?t=1\nhttps://www.instagram.com/reel/AAA111/\n")

    def test_rien_a_ajouter(self):
        with tempfile.TemporaryDirectory() as dossier:
            boite = Path(dossier) / "inbox.txt"
            self.assertEqual(inbox_server.ajouter_a_la_boite(boite, []), 0)
            self.assertFalse(boite.exists())


class JetonDeConfig(unittest.TestCase):
    """jeton_de_config : lecture de INBOX_TOKEN dans config.env."""

    def test_lit_le_jeton(self):
        with tempfile.TemporaryDirectory() as dossier:
            (Path(dossier) / "config.env").write_text(
                '# commentaire\nNOM="Mon Bobine"\nINBOX_TOKEN="abc123"\n',
                encoding="utf-8")
            jeton = inbox_server.jeton_de_config(Path(dossier), Path(dossier))
        self.assertEqual(jeton, "abc123")

    def test_absent(self):
        with tempfile.TemporaryDirectory() as dossier:
            self.assertEqual(inbox_server.jeton_de_config(Path(dossier), Path(dossier)), "")


class CorpsJson(unittest.TestCase):
    """liens_du_corps : tolère un corps JSON (les Raccourcis iOS en envoient)."""

    def test_json_slashes_echappes(self):
        corps = '{"text":"https:\\/\\/www.instagram.com\\/reel\\/DeM2rcXDP6M\\/"}'
        self.assertEqual(inbox_server.liens_du_corps(corps),
                         ["https://www.instagram.com/reel/DeM2rcXDP6M/"])

    def test_json_liste_imbriquee(self):
        corps = '["https://youtu.be/BBB222?t=1", {"url": "https://youtu.be/CCC333"}]'
        self.assertEqual(inbox_server.liens_du_corps(corps),
                         ["https://youtu.be/BBB222?t=1", "https://youtu.be/CCC333"])

    def test_json_invalide_retombe_sur_le_brut(self):
        corps = '{ "text": https://youtu.be/BBB222 '
        self.assertEqual(inbox_server.liens_du_corps(corps), ["https://youtu.be/BBB222"])


if __name__ == "__main__":
    unittest.main()


class MasquerJeton(unittest.TestCase):
    """masquer_jeton : le jeton n'apparaît jamais dans le journal."""

    def test_chemin_et_parametre(self):
        self.assertEqual(inbox_server.masquer_jeton('"POST /push/s3cr3t HTTP/1.1" 202 -'),
                         '"POST /push/*** HTTP/1.1" 202 -')
        self.assertEqual(inbox_server.masquer_jeton('"POST /push?token=s3cr3t&x=1 HTTP/1.1"'),
                         '"POST /push?token=***&x=1 HTTP/1.1"')

    def test_sans_jeton(self):
        self.assertEqual(inbox_server.masquer_jeton('"POST /push HTTP/1.1" 401 -'),
                         '"POST /push HTTP/1.1" 401 -')


class HealthJeton(unittest.TestCase):
    """GET /health : sans en-tête = vivant ; avec Bearer = le jeton est réellement testé."""

    def setUp(self):
        import threading
        self.serveur = inbox_server.ThreadingHTTPServer(("127.0.0.1", 0), inbox_server.BoiteHandler)
        self.serveur.jeton = "bon-jeton"
        self.serveur.inbox = Path("/nonexistent/inbox.txt")
        fil = threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        fil.start()

        def fermer():
            self.serveur.shutdown()
            self.serveur.server_close()
            fil.join(timeout=2)
        self.addCleanup(fermer)

    def health(self, entete=None):
        import http.client
        connexion = http.client.HTTPConnection("127.0.0.1", self.serveur.server_address[1], timeout=2)
        try:
            connexion.request("GET", "/health", headers={"Authorization": entete} if entete else {})
            return connexion.getresponse().status
        finally:
            connexion.close()

    def test_sans_entete(self):
        self.assertEqual(self.health(), 200)

    def test_bearer_valide(self):
        self.assertEqual(self.health("Bearer bon-jeton"), 200)

    def test_bearer_faux_ou_vide(self):
        self.assertEqual(self.health("Bearer faux"), 401)
        self.assertEqual(self.health("Bearer "), 401)


class MessagesLangue(unittest.TestCase):
    """Réponses visibles de la boîte à liens : anglais par défaut, français par LANGUE_INTERFACE."""

    def setUp(self):
        import threading
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name)
        self.serveur = inbox_server.ThreadingHTTPServer(("127.0.0.1", 0), inbox_server.BoiteHandler)
        self.serveur.jeton = "bon-jeton"
        self.serveur.inbox = self.vault / "inbox.txt"
        self.serveur.vault = self.vault
        fil = threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        fil.start()

        def fermer():
            self.serveur.shutdown()
            self.serveur.server_close()
            fil.join(timeout=2)
        self.addCleanup(fermer)

    def appel(self, env, methode, chemin, corps=None, bearer="bon-jeton"):
        import http.client
        entetes = {"Authorization": "Bearer " + bearer} if bearer else {}
        with mock.patch.dict(os.environ, env, clear=True):
            connexion = http.client.HTTPConnection("127.0.0.1", self.serveur.server_address[1], timeout=2)
            try:
                connexion.request(methode, chemin, body=corps, headers=entetes)
                reponse = connexion.getresponse()
                return reponse.status, reponse.read().decode("utf-8").strip()
            finally:
                connexion.close()

    def test_anglais_par_defaut(self):
        self.assertEqual(self.appel({}, "POST", "/push", "x", bearer=""), (401, "missing or invalid token"))
        self.assertEqual(self.appel({}, "POST", "/push", "aucun lien"),
                         (400, "no Instagram/TikTok/YouTube/Facebook link recognised"))
        self.assertEqual(self.appel({}, "POST", "/push", "https://youtu.be/AAA111"), (202, "1 link(s) added to the inbox"))
        self.assertEqual(self.appel({}, "GET", "/nimporte-quoi")[1], "unknown")
        self.assertEqual(self.appel({}, "POST", "/ailleurs", "x")[1], "unknown, use POST /push")
        statut, page = self.appel({}, "GET", "/")
        self.assertEqual(statut, 200)
        self.assertIn("link inbox", page)
        self.assertEqual(self.appel({}, "GET", "/health"), (200, "ok"))

    def test_francais_par_variable(self):
        env = {"LANGUE_INTERFACE": "fr"}
        self.assertEqual(self.appel(env, "POST", "/push", "x", bearer=""), (401, "jeton manquant ou invalide"))
        self.assertEqual(self.appel(env, "POST", "/push", "https://youtu.be/AAA111"),
                         (202, "1 lien(s) ajouté(s) à la boîte"))
        self.assertEqual(self.appel(env, "POST", "/ailleurs", "x")[1], "inconnu \u2014 utilise POST /push")

    def test_francais_par_config_env_du_vault(self):
        (self.vault / "config.env").write_text("LANGUE_INTERFACE=fr\n", encoding="utf-8")
        self.assertEqual(self.appel({}, "POST", "/push", "x", bearer=""), (401, "jeton manquant ou invalide"))
        (self.vault / "config.env").write_text("LANGUE_INTERFACE=en\n", encoding="utf-8")
        self.assertEqual(self.appel({}, "POST", "/push", "x", bearer=""), (401, "missing or invalid token"))

    def test_statuts_inchanges_dans_les_deux_langues(self):
        for env in ({}, {"LANGUE_INTERFACE": "fr"}):
            self.assertEqual(self.appel(env, "POST", "/push", "x", bearer="")[0], 401)
            self.assertEqual(self.appel(env, "POST", "/push", "aucun lien")[0], 400)
            self.assertEqual(self.appel(env, "GET", "/zzz")[0], 404)

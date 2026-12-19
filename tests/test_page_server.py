#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests de page_server.py — whitelist des fichiers, lecture du mot de passe, auth Basic.

Lancement (aucune dépendance à installer) :

    python3 -m unittest discover -s tests
"""

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import page_server  # noqa: E402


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


class FichierDemande(unittest.TestCase):
    """fichier_demande : whitelist stricte (page et carte uniquement)."""

    def test_routes_autorisees(self):
        self.assertEqual(page_server.fichier_demande("/"), "vault.html")
        self.assertEqual(page_server.fichier_demande("/vault.html"), "vault.html")
        self.assertEqual(page_server.fichier_demande("/graph.html"), "graph.html")

    def test_query_et_fragment_ignores(self):
        self.assertEqual(page_server.fichier_demande("/graph.html?x=1"), "graph.html")
        self.assertEqual(page_server.fichier_demande("/vault.html#top"), "vault.html")

    def test_tout_le_reste_refuse(self):
        for chemin in ("/config.env", "/../config.env", "/raw/yt_abc.md",
                       "/journal.json", "/index.md", "/.inbox-local.txt",
                       "/systemd/bobine-watch.service"):
            self.assertIsNone(page_server.fichier_demande(chemin), chemin)


class Auth(unittest.TestCase):
    """verifier_auth : en-tête Basic, comparaison stricte."""

    def entete(self, identifiant, motdepasse):
        brut = ("%s:%s" % (identifiant, motdepasse)).encode()
        return "Basic " + base64.b64encode(brut).decode()

    def test_bon_mot_de_passe(self):
        self.assertTrue(page_server.verifier_auth(self.entete("bobine", "abc123"), "abc123"))
        self.assertTrue(page_server.verifier_auth(self.entete("", "abc123"), "abc123"))

    def test_mauvais_mot_de_passe(self):
        self.assertFalse(page_server.verifier_auth(self.entete("bobine", "abcd"), "abc123"))

    def test_entetes_invalides(self):
        for entete in ("", "Bearer xyz", "Basic ???!!!"):
            self.assertFalse(page_server.verifier_auth(entete, "abc123"), entete)

    def test_sans_mot_de_passe_configure(self):
        self.assertFalse(page_server.verifier_auth(self.entete("a", "b"), ""))


class ConfigMotDePasse(unittest.TestCase):
    """mot_de_passe_de_config : lecture de PAGE_PASSWORD dans config.env."""

    def test_lit_le_mot_de_passe(self):
        with tempfile.TemporaryDirectory() as dossier:
            (Path(dossier) / "config.env").write_text(
                '# commentaire\nNOM="Mon Bobine"\nPAGE_PASSWORD="secret-42"\n',
                encoding="utf-8")
            trouve = page_server.mot_de_passe_de_config(Path(dossier), Path(dossier))
        self.assertEqual(trouve, "secret-42")

    def test_absent(self):
        with tempfile.TemporaryDirectory() as dossier:
            self.assertEqual(page_server.mot_de_passe_de_config(Path(dossier), Path(dossier)), "")


class AccesAutorise(unittest.TestCase):
    """acces_autorise : sans mot de passe (protection en amont) ou Basic valide."""

    def entete(self, identifiant, motdepasse):
        brut = ("%s:%s" % (identifiant, motdepasse)).encode()
        return "Basic " + base64.b64encode(brut).decode()

    def test_sans_mot_de_passe_configure(self):
        self.assertTrue(page_server.acces_autorise("", ""))
        self.assertTrue(page_server.acces_autorise("", self.entete("a", "b")))

    def test_avec_mot_de_passe(self):
        self.assertTrue(page_server.acces_autorise("abc123", self.entete("bobine", "abc123")))
        self.assertFalse(page_server.acces_autorise("abc123", ""))
        self.assertFalse(page_server.acces_autorise("abc123", self.entete("bobine", "mauvais")))



class ServeurDemander(unittest.TestCase):
    """Vraies requêtes HTTP, fournisseur entièrement simulé, y compris un tunnel public."""

    def setUp(self):
        import os
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Chemin réel : le serveur résout son dossier (macOS : /var -> /private/var).
        self.vault = Path(self.tmp.name).resolve()
        (self.vault / "vault.html").write_text("<html>Bibliothèque fictive</html>", encoding="utf-8")
        (self.vault / "graph.html").write_text("<html>Carte</html>", encoding="utf-8")
        (self.vault / "config.env").write_text("DEEPSEEK_API_KEY=cle-secrete-test\n", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.mock = mock.patch.object(page_server, "repondre_borne", return_value={
            "reponse": "Réponse fictive.", "sources": []}).start()
        self.addCleanup(mock.patch.stopall)
        self.serveurs = []
        self.addCleanup(self.fermer)
        self.srv = self.ouvrir(local=True)

    def ouvrir(self, **kwargs):
        import threading
        serveur = page_server.ServeurBobine(("127.0.0.1", 0), self.vault, **kwargs)
        thread = threading.Thread(target=serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.serveurs.append((serveur, thread))
        return serveur

    def fermer(self):
        for s, t in self.serveurs:
            s.shutdown()
            s.server_close()
            t.join(timeout=2)

    def requete(self, methode="GET", chemin="/api/bobine", corps=None, headers=None, serveur=None):
        import http.client
        import json
        s = serveur or self.srv
        connexion = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=2)
        try:
            connexion.request(methode, chemin, body=corps, headers=headers or {})
            rep = connexion.getresponse()
            texte = rep.read().decode("utf-8")
            try:
                objet = json.loads(texte)
            except ValueError:
                objet = texte
            return rep.status, dict(rep.getheaders()), objet
        finally:
            connexion.close()

    def entetes(self, serveur=None, public=False):
        s = serveur or self.srv
        origine = s.origine_publique if public else "http://127.0.0.1:" + str(s.server_address[1])
        from urllib.parse import urlsplit
        h = {"Content-Type": "application/json", "Origin": origine, "Host": urlsplit(origine).netloc,
             "Sec-Fetch-Site": "same-origin", "X-Bobine-Token": s.jeton}
        if s.mot_de_passe:
            h["Authorization"] = "Basic " + base64.b64encode(("bobine:" + s.mot_de_passe).encode()).decode()
        return h

    def post(self, headers=None, question="organisation", serveur=None, public=False, brut=None):
        import json
        h = self.entetes(serveur, public) if headers is None else headers
        return self.requete("POST", "/api/demander", brut if brut is not None else json.dumps({"question": question}), h, serveur)

    def test_decouverte_et_post_legitime(self):
        statut, h, d = self.requete()
        self.assertEqual(statut, 200)
        self.assertTrue(d["disponible"])
        self.assertEqual(d["jeton"], self.srv.jeton)
        self.assertNotIn("cle-secrete-test", str(d))
        self.assertEqual(h["Cache-Control"], "no-store")
        self.assertEqual(self.post()[0], 200)
        self.mock.assert_called_once_with(self.vault, "organisation", historique=[], fiche=None)

    def test_erreur_interne_journalisee_sans_contenu_prive(self):
        self.mock.side_effect = RuntimeError("cle-secrete-test question privée")
        statut, _, rep = self.post(question="question tres privee")
        self.assertEqual((statut, rep["code"]), (503, "indisponible"))
        journal = self.vault / page_server.demander.JOURNAL_ERREURS
        contenu = journal.read_text(encoding="utf-8")
        self.assertRegex(contenu.strip(), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z code=indisponible classe=RuntimeError$")
        self.assertNotIn("cle-secrete-test", contenu)
        self.assertNotIn("question tres privee", contenu)
        self.assertNotIn(str(self.vault), contenu)

    def test_politique_referent_compatible_safari(self):
        # WebKit envoie Origin: null quand la politique vaut no-referrer : le
        # contrôle d'origine refuserait alors toute question depuis Safari.
        for methode, chemin, corps in (("GET", "/", None), ("GET", "/vault.html", None),
                                       ("GET", "/api/bobine", None), ("GET", "/health", None),
                                       ("GET", "/inconnu", None)):
            _, entetes, _ = self.requete(methode, chemin, corps)
            self.assertEqual(entetes.get("Referrer-Policy"), "same-origin", chemin)
        _, entetes, _ = self.post()
        self.assertEqual(entetes.get("Referrer-Policy"), "same-origin")
        h = self.entetes()
        h["Origin"] = "https://pirate.example"
        _, entetes, _ = self.post(headers=h)
        self.assertEqual(entetes.get("Referrer-Policy"), "same-origin")

    def test_origine_nulle_toujours_refusee_meme_en_same_origin(self):
        # Le correctif porte sur l'en-tête émis, pas sur un assouplissement du contrôle.
        h = self.entetes()
        h["Origin"] = "null"
        self.assertEqual(self.post(headers=h)[0], 403)
        self.mock.assert_not_called()

    def test_autre_site_tente_appeler_et_obtenir_jeton(self):
        h = self.entetes()
        h.update(Origin="https://pirate.example", **{"Sec-Fetch-Site": "cross-site"})
        # Même avec le jeton connu, un autre site est refusé.
        self.assertEqual(self.post(headers=h)[0], 403)
        self.assertEqual(self.requete(headers=h)[0], 403)
        status, entetes, _ = self.requete("OPTIONS", "/api/demander", headers={
            "Origin": "https://pirate.example", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-Bobine-Token,Content-Type"})
        self.assertEqual(status, 403)
        self.assertFalse(any(n.lower().startswith("access-control-allow") for n in entetes))
        self.mock.assert_not_called()
        self.assertFalse((self.vault / page_server.FICHIER_COMPTEUR).exists())

    def test_origine_nulle_absente_et_jeton_obligatoire(self):
        for champ, valeur in (("Origin", None), ("Origin", "null"), ("X-Bobine-Token", None),
                              ("X-Bobine-Token", "invalide"), ("Sec-Fetch-Site", "same-site"),
                              ("Sec-Fetch-Site", "cross-site")):
            h = self.entetes()
            if valeur is None:
                del h[champ]
            else:
                h[champ] = valeur
            self.assertEqual(self.post(headers=h)[0], 403, (champ, valeur))
        self.mock.assert_not_called()

    def test_ancien_navigateur_sans_sec_fetch_origin_et_jeton_restent_requis(self):
        h = self.entetes()
        del h["Sec-Fetch-Site"]
        self.assertEqual(self.post(headers=h)[0], 200)

    def test_rebinding_et_faux_forwarded_refuses(self):
        h = self.entetes()
        h.update(Host="pirate.example", Origin="http://pirate.example",
                 **{"X-Forwarded-Host": "127.0.0.1", "X-Forwarded-Proto": "http"})
        self.assertEqual(self.post(headers=h)[0], 403)
        self.assertEqual(self.requete(headers=h)[0], 403)
        h = self.entetes()
        h["Origin"] = "http://localhost:" + str(self.srv.server_address[1])
        self.assertEqual(self.post(headers=h)[0], 403)  # deux origines locales distinctes

    def test_formulaire_et_payload_trop_long_refuses_avant_moteur(self):
        for contenu in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            h = self.entetes()
            h["Content-Type"] = contenu
            self.assertEqual(self.post(headers=h)[0], 415)
        self.assertEqual(self.post(brut="x" * (page_server.MAX_CORPS + 1))[0], 413)
        for brut in ("{", "null", "[]", '{"question":42}', '{"question":"x", "chemin":"/etc/passwd"}'):
            self.assertEqual(self.post(brut=brut)[0], 400)
        self.assertEqual(self.post(question="x" * 2001)[0], 400)
        self.mock.assert_not_called()

    def test_corps_transfert_chunked_et_encodage_refuses(self):
        for champ in ("Transfer-Encoding", "Content-Encoding"):
            h = self.entetes()
            h[champ] = "chunked" if champ == "Transfer-Encoding" else "gzip"
            self.assertEqual(self.post(headers=h)[0], 400)
        self.mock.assert_not_called()

    def test_tunnel_public_exige_auth_origine_et_limite_globale(self):
        s = self.ouvrir(mot_de_passe="secret-page", origine="https://bobine.example")
        self.assertEqual(self.requete(headers={"Host": "bobine.example"}, serveur=s)[0], 401)
        h = self.entetes(s, public=True)
        self.assertEqual(self.requete(headers=h, serveur=s)[0], 200)
        for _ in range(page_server.MAX_PAR_MINUTE):
            self.assertEqual(self.post(serveur=s, public=True)[0], 200)
        # Changer l'IP annoncée ne contourne pas la limite commune à l'installation.
        h["X-Forwarded-For"] = "192.0.2.123"
        self.assertEqual(self.post(headers=h, serveur=s)[0], 429)
        self.assertEqual(self.mock.call_count, page_server.MAX_PAR_MINUTE)
        h["Origin"] = "https://autre.example"
        self.assertEqual(self.post(headers=h, serveur=s)[0], 403)

    def test_adresse_publique_sans_origine_lecture_seule(self):
        s = self.ouvrir(mot_de_passe="p")
        h = {"Host": "bobine.example", "Authorization": "Basic " + base64.b64encode(b":p").decode()}
        self.assertEqual(self.requete(chemin="/vault.html", headers=h, serveur=s)[0], 200)
        self.assertEqual(self.requete(headers=h, serveur=s)[0], 403)

    def test_tunnel_amont_garde_origine_et_jeton(self):
        s = self.ouvrir(amont=True, origine="https://bobine.example")
        self.assertEqual(self.post(serveur=s, public=True)[0], 200)
        h = self.entetes(s, public=True)
        h.pop("X-Bobine-Token")
        self.assertEqual(self.post(headers=h, serveur=s)[0], 403)

    def test_quota_journalier_persistant_apres_redemarrage(self):
        import json
        import time
        chemin = self.vault / page_server.FICHIER_COMPTEUR
        chemin.write_text(json.dumps([time.time() - 120] * page_server.MAX_PAR_JOUR), encoding="utf-8")
        self.assertEqual(self.post()[0], 429)
        s2 = self.ouvrir(local=True)
        self.assertEqual(self.post(serveur=s2)[0], 429)
        self.mock.assert_not_called()

    def test_compteur_abime_ne_remet_pas_le_quota_a_zero(self):
        chemin = self.vault / page_server.FICHIER_COMPTEUR
        chemin.write_text("abîmé", encoding="utf-8")
        self.assertEqual(self.post()[0], 503)
        self.assertEqual(chemin.read_text(encoding="utf-8"), "abîmé")
        self.mock.assert_not_called()

    def test_pas_de_conversation_ecrite_compteur_prive(self):
        import json
        import stat
        self.post(question="QUESTION PRIVEE")
        chemin = self.vault / page_server.FICHIER_COMPTEUR
        d = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(len(d), 1)
        self.assertIsInstance(d[0], (int, float))
        self.assertEqual(stat.S_IMODE(chemin.stat().st_mode), 0o600)
        self.assertEqual(self.requete(chemin="/" + page_server.FICHIER_COMPTEUR)[0], 404)

    def test_deux_questions_simultanees_et_verrou_libere(self):
        import threading
        entree, liberation = threading.Event(), threading.Event()
        def attente(*args, **kwargs):
            entree.set()
            liberation.wait(2)
            return {"reponse": "Réponse", "sources": []}
        self.mock.side_effect = attente
        resultats = []
        t = threading.Thread(target=lambda: resultats.append(self.post()))
        t.start()
        try:
            self.assertTrue(entree.wait(1))
            self.assertEqual(self.post()[0], 409)
            autre = self.ouvrir(local=True)
            self.assertEqual(self.post(serveur=autre)[0], 409)
        finally:
            liberation.set()
            t.join(3)
        self.assertEqual(resultats[0][0], 200)
        self.assertEqual(self.post()[0], 200)

    def test_panne_fournisseur_sans_secret_et_sans_blocage(self):
        self.mock.side_effect = RuntimeError("cle-secrete-test")
        status, _, d = self.post()
        self.assertEqual(status, 503)
        self.assertNotIn("cle-secrete-test", str(d))
        self.mock.side_effect = page_server.demander.ErreurDemande("Réessaie plus tard.", "delai_depasse")
        self.assertEqual(self.post()[0], 504)
        self.mock.side_effect = None
        self.assertEqual(self.post()[0], 200)

    def test_fichiers_secrets_jamais_servis(self):
        for nom in ("config.env", "raw/a.md", "Mon%20profil.txt", "index.md", "../config.env", ".bobine-jeton"):
            self.assertEqual(self.requete(chemin="/" + nom)[0], 404)
        # Le profil est modifiable (PR Profil éditable) ; un corps incomplet est refusé.
        self.assertEqual(self.requete("POST", "/api/profil", "{}", self.entetes())[0], 400)
        (self.vault / "vault.html").unlink()
        (self.vault / "vault.html").symlink_to(self.vault / "config.env")
        self.assertEqual(self.requete(chemin="/vault.html")[0], 404)

    def test_sans_cle_aucun_jeton_actif(self):
        (self.vault / "config.env").unlink()
        etat = self.requete()[2]
        # Le jeton reste fourni pour le profil ; le chat est déclaré indisponible.
        self.assertFalse(etat["disponible"])
        self.assertTrue(etat["profil"])
        self.assertEqual(self.post()[0], 503)
        self.mock.assert_not_called()

    def test_mac_refuse_toute_ecoute_reseau(self):
        for adresse in ("0.0.0.0", "::", "localhost", "192.0.2.1"):
            with self.assertRaises(ValueError):
                page_server.ServeurBobine((adresse, 0), self.vault, local=True)
        with self.assertRaises(ValueError):
            page_server.ServeurBobine(("127.0.0.1", 0), self.vault, local=True, origine="https://bobine.example")
        with self.assertRaises(ValueError):
            page_server.ServeurBobine(("127.0.0.1", 0), self.vault)

    def test_origines_configurees_strictes(self):
        for valeur in ("null", "https://bobine.example/a", "https://u:p@bobine.example", "https://bobine.example#x",
                       "https://bobine.example?x=y", "https://bobine.example\n", "http://bobine.example:99999"):
            self.assertIsNone(page_server.origine_valide(valeur), valeur)
        self.assertEqual(page_server.origine_valide("https://bobine.example:443"), "https://bobine.example")

    def test_parite_du_nouveau_coeur(self):
        racine = Path(__file__).resolve().parents[1]
        if racine.name == "linux":
            racine = racine.parent
        # Dans un vault installé sans dépôt, ce garde-fou n'est pas applicable.
        if not (racine / "linux").is_dir():
            self.skipTest("Pas de dépôt complet")
        for fichier in ("page_server.py", "demander.py", "tests/test_demander.py", "tests/test_page_server.py"):
            self.assertEqual((racine / fichier).read_bytes(), (racine / "linux" / fichier).read_bytes(), fichier)


    def test_requetes_intersites_nepuisent_pas_admission_legitime(self):
        for _ in range(125):
            h = self.entetes()
            h["Origin"] = "https://pirate.example"
            self.assertEqual(self.post(headers=h)[0], 403)
        self.assertEqual(self.requete()[0], 200)
        self.assertEqual(self.post()[0], 200)

    def test_non_authentifie_nepuise_pas_admission_publique(self):
        s = self.ouvrir(mot_de_passe="secret", origine="https://bobine.example")
        for _ in range(125):
            self.assertEqual(self.requete(serveur=s, headers={"Host": "bobine.example"})[0], 401)
        self.assertEqual(self.post(serveur=s, public=True)[0], 200)

    def test_echeance_absolue_entetes_et_corps_lents(self):
        import socket
        import time
        from unittest import mock
        with mock.patch.object(page_server, "DELAI_ENTREE", 0.15):
            for corps in (False, True):
                client = socket.create_connection(self.srv.server_address, timeout=1)
                try:
                    if corps:
                        h = self.entetes()
                        texte = "POST /api/demander HTTP/1.1\r\n" + "".join(k + ": " + v + "\r\n" for k, v in h.items())
                        client.sendall((texte + "Content-Length: 2000\r\n\r\n").encode())
                    else:
                        client.sendall(b"GET / HTTP/1.1\r\nX-Lent: ")
                    debut = time.monotonic()
                    while time.monotonic() - debut < 0.3:
                        try:
                            client.sendall(b"x")
                        except OSError:
                            break
                        time.sleep(0.025)
                    self.assertFalse(self.srv.occupe.locked())
                    # Le serveur a libéré sa connexion, malgré les octets réguliers.
                    self.assertEqual(self.srv.connexions._value, page_server.MAX_CONNEXIONS)
                finally:
                    client.close()
        self.mock.assert_not_called()
        self.assertEqual(self.post()[0], 200)

    def test_entetes_dupliques_refuses(self):
        import http.client
        for nom, valeur in (("Host", "pirate.example"), ("Origin", "https://pirate.example"),
                            ("X-Bobine-Token", self.srv.jeton), ("Content-Length", "25")):
            c = http.client.HTTPConnection(*self.srv.server_address, timeout=1)
            try:
                c.putrequest("POST", "/api/demander", skip_host=True)
                for k, v in self.entetes().items():
                    c.putheader(k, v)
                c.putheader("Content-Length", "25")
                c.putheader(nom, valeur)
                c.endheaders(b'{"question":"organisation"}')
                r = c.getresponse()
                self.assertIn(r.status, (403, 411))
                r.read()
            finally:
                c.close()
        self.mock.assert_not_called()

    def test_compteur_verrou_interprocessus(self):
        import fcntl
        import os
        verrou = (self.vault / page_server.FICHIER_COMPTEUR).with_suffix(".lock")
        fd = os.open(verrou, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                page_server.Compteur(self.vault).reserver()
        finally:
            os.close(fd)
        self.assertIsNone(page_server.Compteur(self.vault).reserver())


class MoteurIsole(unittest.TestCase):
    def test_sous_processus_sans_fournisseur_si_aucune_fiche(self):
        from unittest import mock
        import os
        with tempfile.TemporaryDirectory() as dossier, mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True):
            r = page_server.repondre_borne(Path(dossier), "une question absente")
            self.assertEqual(r["sources"], [])
            self.assertEqual(r["reponse"], page_server.demander.SANS_RESULTAT)

    def test_delai_global_arrete_et_recolte_le_processus(self):
        import subprocess
        import time
        from unittest import mock
        vrai_popen = subprocess.Popen
        enfants = []
        def lent(*args, **kwargs):
            # Simule un DNS, une poignée TLS ou des en-têtes sans fin.
            self.assertNotIn("cle-secrete", str(args))
            enfant = vrai_popen([sys.executable, "-c", "import time; time.sleep(5)"], **kwargs)
            enfants.append(enfant)
            return enfant
        with tempfile.TemporaryDirectory() as dossier, mock.patch.object(page_server.subprocess, "Popen", side_effect=lent), \
                mock.patch.object(page_server, "DELAI_DEMANDE", 0.2):
            avant = time.monotonic()
            with self.assertRaises(page_server.demander.ErreurDemande) as e:
                page_server.repondre_borne(Path(dossier), "question privée")
            self.assertEqual(e.exception.code, "delai_depasse")
            self.assertLess(time.monotonic() - avant, 2)
            self.assertIsNotNone(enfants[0].poll())

    def test_isolation_vers_faux_fournisseur_http_reel(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        demandes = []
        class FauxFournisseur(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                demandes.append(d)
                identifiant = json.loads(d["messages"][1]["content"])["fiches"][0]["id"]
                resultat = json.dumps({"reponse": "Le vélo utilise une chambre à air.", "sources": [identifiant]})
                corps = json.dumps({"choices": [{"message": {"content": resultat}, "finish_reason": "stop"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)
        serveur = ThreadingHTTPServer(("127.0.0.1", 0), FauxFournisseur)
        t = threading.Thread(target=serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as dossier:
                r = Path(dossier)
                (r / "raw").mkdir()
                (r / "raw/yt_velo00001.md").write_text("---\nsource: https://youtu.be/velo00001\n---\n# Le vélo\n## Transcription\nLe vélo utilise une chambre à air.", encoding="utf-8")
                (r / "index.md").write_text("### Le vélo\n- lien : https://youtu.be/velo00001\n- auteur : Test\n- thèmes : vélo\n- contenu : Réparer son vélo.\n", encoding="utf-8")
                (r / "config.env").write_text("API_KEY=faux-service-local\nAPI_MODEL=demo\nAPI_BASE_URL=http://127.0.0.1:" + str(serveur.server_port), encoding="utf-8")
                resultat = page_server.repondre_borne(r, "Comment réparer mon vélo ?")
                self.assertEqual(len(demandes), 1)
                self.assertEqual(resultat["sources"][0]["ancre"], "#f-yt_velo00001")
                self.assertNotIn("faux-service-local", str(resultat))
        finally:
            serveur.shutdown()
            serveur.server_close()
            t.join(1)


class ServeurProfil(unittest.TestCase):
    """Profil éditable : mêmes protections que Demander, écriture sûre, sans clé API."""

    def setUp(self):
        import os
        import threading
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name).resolve()
        (self.vault / "vault.html").write_text("<html>page</html>", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.regenerer_reel = page_server.regenerer_page
        self.regen = mock.patch.object(page_server, "regenerer_page", return_value=True).start()
        self.addCleanup(mock.patch.stopall)
        self.srv = page_server.ServeurBobine(("127.0.0.1", 0), self.vault, local=True)
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self._fermer)
        self.fichier = self.vault / "Mon profil.txt"

    def _fermer(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=2)

    def requete(self, methode, chemin, corps=None, headers=None):
        import http.client
        import json
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=3)
        try:
            c.request(methode, chemin, body=corps, headers=headers or {})
            r = c.getresponse()
            texte = r.read().decode("utf-8")
            try:
                return r.status, json.loads(texte)
            except ValueError:
                return r.status, texte
        finally:
            c.close()

    def entetes(self, **extra):
        origine = "http://127.0.0.1:" + str(self.srv.server_address[1])
        h = {"Content-Type": "application/json", "Origin": origine, "Host": origine[7:],
             "Sec-Fetch-Site": "same-origin", "X-Bobine-Token": self.srv.jeton}
        h.update(extra)
        return h

    def lire(self):
        return self.requete("GET", "/api/profil", headers=self.entetes())

    def enregistrer(self, texte, version=None, headers=None):
        import json
        if version is None:
            version = self.lire()[1]["version"]
        return self.requete("POST", "/api/profil", json.dumps({"texte": texte, "version": version}),
                            headers or self.entetes())

    def test_sans_cle_le_profil_reste_modifiable(self):
        statut, etat = self.requete("GET", "/api/bobine", headers=self.entetes())
        self.assertEqual(statut, 200)
        self.assertFalse(etat["disponible"])
        self.assertTrue(etat["profil"])
        self.assertEqual(etat["jeton"], self.srv.jeton)
        statut, rep = self.enregistrer("Je vends ma céramique en ligne.")
        self.assertEqual(statut, 200, rep)
        self.assertEqual(rep["texte"], "Je vends ma céramique en ligne.")

    def test_ecriture_atomique_privee_avec_entete_et_lecture_par_bobine(self):
        import stat
        from enrichir import empreinte_profil, lire_profil
        statut, rep = self.enregistrer("  Ligne une.\r\nLigne deux #IA  \n\n")
        self.assertEqual(statut, 200, rep)
        contenu = self.fichier.read_text(encoding="utf-8")
        self.assertTrue(contenu.startswith(page_server.ENTETE_PROFIL))
        self.assertEqual(lire_profil(self.vault), "Ligne une.\nLigne deux #IA")
        self.assertEqual(stat.S_IMODE(self.fichier.stat().st_mode), 0o600)
        self.assertEqual(rep["empreinte"], empreinte_profil("Ligne une.\nLigne deux #IA"))
        self.assertTrue(rep["page_actualisee"])
        self.regen.assert_called_once_with(self.vault)
        self.assertEqual(list(self.vault.glob(".bobine-profil-*")), [])

    def test_vider_le_profil(self):
        from enrichir import lire_profil
        self.enregistrer("Un texte.")
        statut, rep = self.enregistrer("")
        self.assertEqual(statut, 200)
        self.assertEqual(lire_profil(self.vault), "")
        self.assertEqual(rep["empreinte"], "")
        self.assertTrue(self.fichier.exists())  # en-tête explicatif conservé

    def test_modification_faite_ailleurs_refusee_sans_ecraser(self):
        version = self.lire()[1]["version"]
        self.fichier.write_text("Écrit à la main ailleurs.\n", encoding="utf-8")
        statut, rep = self.enregistrer("Texte de l'onglet.", version=version)
        self.assertEqual(statut, 409)
        self.assertEqual(rep["code"], "profil_modifie")
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), "Écrit à la main ailleurs.\n")
        self.regen.assert_not_called()

    def test_autre_site_ne_peut_pas_modifier_le_profil(self):
        import json
        corps = json.dumps({"texte": "Pirate", "version": ""})
        refus = [self.entetes(Origin="https://pirate.example", **{"Sec-Fetch-Site": "cross-site"}),
                 self.entetes(Origin="null"), self.entetes(**{"X-Bobine-Token": "faux"}),
                 self.entetes(**{"Sec-Fetch-Site": "same-site"})]
        sans = self.entetes()
        del sans["Origin"]
        refus.append(sans)
        for h in refus:
            self.assertEqual(self.requete("POST", "/api/profil", corps, h)[0], 403)
        h = self.entetes(**{"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(self.requete("POST", "/api/profil", "texte=Pirate", h)[0], 415)
        self.assertEqual(self.requete("GET", "/api/profil",
                                      headers=self.entetes(Origin="https://pirate.example"))[0], 403)
        self.assertFalse(self.fichier.exists())
        self.regen.assert_not_called()

    def test_textes_refuses_avec_message_simple(self):
        for texte, code in (("x" * 1501, "profil_trop_long"), ("Bonjour\n# titre", "profil_diese"),
                            ("  #IA en début", "profil_diese"), ("caché\x00", "profil_invalide"),
                            (42, "profil_invalide")):
            statut, rep = self.enregistrer(texte)
            self.assertEqual(statut, 400, texte)
            self.assertEqual(rep["code"], code)
            self.assertNotIn("Traceback", rep["erreur"])
        for brut in ("{", "[]", '{"texte":"a"}', '{"texte":"a","version":"","chemin":"/etc"}'):
            self.assertEqual(self.requete("POST", "/api/profil", brut, self.entetes())[0], 400)
        self.assertEqual(self.requete("POST", "/api/profil", "x" * (page_server.MAX_CORPS_PROFIL + 1),
                                      self.entetes())[0], 413)
        self.assertFalse(self.fichier.exists())

    def test_lien_symbolique_jamais_suivi(self):
        cible = self.vault.parent / (self.vault.name + "-secret.txt")
        cible.write_text("secret\n", encoding="utf-8")
        self.addCleanup(cible.unlink)
        self.fichier.symlink_to(cible)
        self.assertEqual(self.lire()[0], 503)
        statut, _ = self.enregistrer("Pirate", version="")
        self.assertIn(statut, (409, 503))
        self.assertEqual(cible.read_text(encoding="utf-8"), "secret\n")
        self.assertTrue(self.fichier.is_symlink())

    def test_page_non_actualisee_mais_profil_enregistre(self):
        from enrichir import lire_profil
        self.regen.return_value = False
        statut, rep = self.enregistrer("Texte.")
        self.assertEqual(statut, 200)
        self.assertFalse(rep["page_actualisee"])
        self.assertEqual(lire_profil(self.vault), "Texte.")

    def test_enregistrements_simultanes(self):
        import fcntl
        import os
        verrou = os.open(self.vault / ".bobine-profil.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX)
            self.assertEqual(self.enregistrer("Texte.")[0], 409)
        finally:
            os.close(verrou)
        self.assertEqual(self.enregistrer("Texte.")[0], 200)

    def test_regeneration_reelle_sans_appel_ia(self):
        # Vrai generate_page.py sur une petite bibliothèque, sans clé ni réseau.
        (self.vault / "index.md").write_text("### Vidéo\n- lien : https://youtu.be/abc\n- auteur : A\n"
                                             "- thèmes : test\n- contenu : Résumé.\n", encoding="utf-8")
        # La carte (numpy) n'est pas l'objet du test : elle est désactivée.
        (self.vault / "config.env").write_text("CARTE=non\n", encoding="utf-8")
        self.assertTrue(self.regenerer_reel(self.vault))
        self.assertIn("Résumé.", (self.vault / "vault.html").read_text(encoding="utf-8"))


class ServeurSuppression(ServeurProfil):
    def test_suppression_complete(self):
        import json
        (self.vault / "config.env").write_text("DEMANDER=non\nCARTE=non\n")
        raw = self.vault / "raw"
        raw.mkdir()
        memos = self.vault / "memos"
        memos.mkdir()
        bloc = "### Vidéo\n- lien : https://youtu.be/abc\n- contenu : Résumé.\n"
        autre = "### Autre\n- lien : https://youtu.be/xyz\n"
        index = self.vault / "index.md"
        index.write_text("# Bibliothèque\n" + bloc + autre)
        fiche = raw / "yt_abc.md"
        fiche.write_text("---\nsource: https://youtu.be/abc\n---\n# Vidéo\n")
        (memos / "yt_abc.json").write_text("{}")
        journal = self.vault / "journal.json"
        journal.write_text(json.dumps({"abc": {"fiche": fiche.name}, "xyz": {"fiche": "yt_xyz.md"}}))
        statut, etat = self.requete("GET", "/api/supprimer", headers=self.entetes())
        self.assertEqual(statut, 200)
        self.assertEqual(etat["jeton"], self.srv.jeton)
        def post(identifiant, headers=None):
            return self.requete("POST", "/api/supprimer", json.dumps({"id": identifiant}),
                                self.entetes() if headers is None else headers)
        self.assertEqual(post("../abc")[0], 400)
        self.assertEqual(post("f-inconnu")[0], 404)
        self.assertEqual(post("f-yt_abc", self.entetes(Origin="https://autre.example"))[0], 403)
        self.assertEqual(post("f-yt_abc", self.entetes(**{"X-Bobine-Token": "faux"}))[0], 403)
        sans = self.entetes()
        del sans["X-Bobine-Token"]
        self.assertEqual(post("f-yt_abc", sans)[0], 403)
        self.srv.mot_de_passe = "test"
        self.assertEqual(post("f-yt_abc")[0], 401)
        self.srv.mot_de_passe = ""
        self.assertEqual(post("f-yt_abc"), (200, {"supprime": True, "id": "f-yt_abc", "page_actualisee": True}))
        self.assertEqual(index.read_text(), "# Bibliothèque\n" + autre)
        self.assertFalse(fiche.exists())
        self.assertFalse((memos / "yt_abc.json").exists())
        self.assertEqual(json.loads(journal.read_text()), {"xyz": {"fiche": "yt_xyz.md"}})
        corbeille = next((self.vault / "corbeille").iterdir())
        self.assertEqual((corbeille / "index.md.bloc").read_text(), bloc)
        self.assertEqual((corbeille / "index.md.avant").read_text(), "# Bibliothèque\n" + bloc + autre)
        self.assertTrue((corbeille / "journal.json.avant").is_file())
        self.assertTrue((corbeille / fiche.name).is_file())
        self.assertTrue((corbeille / "yt_abc.json").is_file())
        self.regen.assert_called_once_with(self.vault)

    def test_suppression_refusee_pendant_le_releve(self):
        import json
        (self.vault / ".watch.lock").mkdir()
        statut, etat = self.requete("POST", "/api/supprimer", json.dumps({"id": "f-yt_abc"}),
                                    self.entetes())
        self.assertEqual(statut, 409, etat)
        self.assertEqual(etat["code"], "occupe")


class ReglageDemander(unittest.TestCase):
    """DEMANDER=non : page lisible, ni chat ni profil éditable, sans redémarrage."""

    def setUp(self):
        import os
        import threading
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name).resolve()
        (self.vault / "vault.html").write_text("<html>page</html>", encoding="utf-8")
        (self.vault / "config.env").write_text("DEEPSEEK_API_KEY=cle-test\n", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.moteur = mock.patch.object(page_server, "repondre_borne",
                                        return_value={"reponse": "ok", "sources": []}).start()
        self.regen = mock.patch.object(page_server, "regenerer_page", return_value=True).start()
        self.addCleanup(mock.patch.stopall)
        self.srv = page_server.ServeurBobine(("127.0.0.1", 0), self.vault, local=True)
        self.t = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.t.start()
        self.addCleanup(self._fermer)

    def _fermer(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.t.join(timeout=2)

    def regler(self, valeur):
        (self.vault / "config.env").write_text("DEEPSEEK_API_KEY=cle-test\nDEMANDER=" + valeur + "\n",
                                               encoding="utf-8")

    def requete(self, methode, chemin, corps=None):
        import http.client
        import json
        origine = "http://127.0.0.1:" + str(self.srv.server_address[1])
        h = {"Content-Type": "application/json", "Origin": origine, "Host": origine[7:],
             "Sec-Fetch-Site": "same-origin", "X-Bobine-Token": self.srv.jeton}
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=3)
        try:
            c.request(methode, chemin, body=corps, headers=h)
            r = c.getresponse()
            texte = r.read().decode("utf-8")
            try:
                return r.status, json.loads(texte)
            except ValueError:
                return r.status, texte
        finally:
            c.close()

    def test_absent_vaut_oui(self):
        statut, etat = self.requete("GET", "/api/bobine")
        self.assertEqual(statut, 200)
        self.assertTrue(etat["disponible"])
        self.assertTrue(etat["profil"])

    def test_desactive_lecture_seule_et_reactivation_sans_redemarrage(self):
        import json
        for valeur in ("non", "NON", "no", "n", "false", "0", "off"):
            with self.subTest(valeur=valeur):
                self.regler(valeur)
                self.assertEqual(self.requete("GET", "/api/bobine")[1],
                                 {"disponible": False, "profil": False, "jeton": ""})
                self.assertEqual(self.requete("GET", "/vault.html")[0], 200)
                statut, rep = self.requete("POST", "/api/demander", json.dumps({"question": "test"}))
                self.assertEqual((statut, rep["code"]), (503, "demander_desactive"))
                self.assertEqual(self.requete("GET", "/api/profil")[0], 503)
                statut, rep = self.requete("POST", "/api/profil", json.dumps({"texte": "x", "version": ""}))
                self.assertEqual((statut, rep["code"]), (503, "demander_desactive"))
        self.moteur.assert_not_called()
        self.regen.assert_not_called()
        self.assertFalse((self.vault / "Mon profil.txt").exists())
        self.regler("oui")
        etat = self.requete("GET", "/api/bobine")[1]
        self.assertTrue(etat["disponible"] and etat["profil"])
        self.assertEqual(self.requete("POST", "/api/demander", json.dumps({"question": "test"}))[0], 200)

    def test_valeurs_alignees_avec_les_scripts(self):
        racine = Path(__file__).resolve().parents[1]
        script = (racine / "page-locale.sh").read_text(encoding="utf-8")
        for valeur in page_server.VALEURS_NON:
            motif = "".join("[" + c.upper() + c.lower() + "]" if c.isalpha() else c for c in valeur)
            self.assertIn(motif, script, valeur)


class ServeurPush(unittest.TestCase):
    """POST /push : boîte à liens sur le serveur de la page, jeton INBOX_TOKEN seul."""

    JETON = "jeton-de-test-0123456789abcdef"
    LIEN = "https://www.instagram.com/reel/Cxyz123AbCd/"

    def setUp(self):
        import threading
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name).resolve()
        self.ecrire_config('INBOX_TOKEN="%s"\n' % self.JETON)
        self.serveur = page_server.ServeurBobine(
            ("127.0.0.1", 0), self.vault, mot_de_passe="mdp-de-page",
            origine="https://bobine.exemple")
        fil = threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        fil.start()

        def fermer():
            self.serveur.shutdown()
            self.serveur.server_close()
            fil.join(timeout=2)
        self.addCleanup(fermer)

    def ecrire_config(self, texte):
        (self.vault / "config.env").write_text(texte, encoding="utf-8")

    def requete(self, methode, chemin, corps=None, headers=None, hote="bobine.exemple"):
        import http.client
        h = {"Host": hote}
        h.update(headers or {})
        connexion = http.client.HTTPConnection("127.0.0.1", self.serveur.server_address[1], timeout=2)
        try:
            connexion.request(methode, chemin, body=corps, headers=h)
            rep = connexion.getresponse()
            return rep.status, rep.read().decode("utf-8")
        finally:
            connexion.close()

    def push(self, corps=None, chemin="/push", bearer=JETON):
        corps = self.LIEN if corps is None else corps
        h = {"Authorization": "Bearer " + bearer} if bearer else {}
        return self.requete("POST", chemin, corps, h)

    def boite(self):
        fichier = self.vault / "inbox.txt"
        return fichier.read_text(encoding="utf-8") if fichier.exists() else None

    def test_202_ajoute_le_lien_dans_la_boite_du_vault(self):
        statut, texte = self.push()
        self.assertEqual((statut, texte.strip()), (202, "1 lien(s) ajouté(s) à la boîte"))
        self.assertEqual(self.boite(), self.LIEN + "\n")
        self.push("https://youtu.be/AAA111 et https://youtu.be/BBB222")
        self.assertEqual(self.boite().splitlines(),
                         [self.LIEN, "https://youtu.be/AAA111", "https://youtu.be/BBB222"])

    def test_jeton_dans_le_chemin_ou_la_requete(self):
        self.assertEqual(self.push(chemin="/push/" + self.JETON, bearer="")[0], 202)
        self.assertEqual(self.push(chemin="/push?token=" + self.JETON, bearer="")[0], 202)

    def test_corps_json(self):
        statut, _ = self.push('{"text":"https:\\/\\/youtu.be\\/JSON123"}')
        self.assertEqual(statut, 202)
        self.assertEqual(self.boite(), "https://youtu.be/JSON123\n")

    def test_400_sans_lien_ou_corps_vide_ou_trop_grand(self):
        self.assertEqual(self.push("pas de lien ici")[0], 400)
        self.assertEqual(self.push("")[0], 400)
        self.assertEqual(self.push(self.LIEN + " " + "x" * (page_server.MAX_CORPS_PUSH + 1))[0], 400)
        self.assertIsNone(self.boite())

    def test_401_jeton_faux_ou_absent_sans_ecriture(self):
        self.assertEqual(self.push(bearer="mauvais")[0], 401)
        self.assertEqual(self.push(bearer="")[0], 401)
        self.assertEqual(self.push(chemin="/push/mauvais", bearer="")[0], 401)
        self.assertIsNone(self.boite())

    def test_pas_de_mot_de_passe_de_page_ni_de_controle_d_origine(self):
        # Aucun en-tête Authorization Basic, Origin ou Sec-Fetch-Site : comme un service worker.
        self.assertEqual(self.push()[0], 202)
        self.assertEqual(self.requete("POST", "/push", self.LIEN,
                                      {"Origin": "chrome-extension://abcdef",
                                       "Sec-Fetch-Site": "cross-site",
                                       "Authorization": "Bearer " + self.JETON})[0], 202)

    def test_mot_de_passe_de_page_n_ouvre_pas_push(self):
        import base64
        basic = "Basic " + base64.b64encode(b"bobine:mdp-de-page").decode()
        statut, _ = self.requete("POST", "/push", self.LIEN, {"Authorization": basic})
        self.assertEqual(statut, 401)
        self.assertIsNone(self.boite())

    def test_503_sans_inbox_token_et_la_page_continue(self):
        self.ecrire_config("NOM=\"x\"\n")
        statut, texte = self.push()
        self.assertEqual((statut, texte.strip()), (503, "INBOX_TOKEN absent de config.env"))
        (self.vault / "vault.html").write_text("<html>page</html>", encoding="utf-8")
        import base64
        basic = "Basic " + base64.b64encode(b"bobine:mdp-de-page").decode()
        statut, texte = self.requete("GET", "/vault.html", headers={"Authorization": basic})
        self.assertEqual((statut, texte), (200, "<html>page</html>"))
        self.assertEqual(self.requete("GET", "/health")[0], 200)

    def test_404_autres_chemins_push(self):
        for chemin in ("/pushx", "/push/a/b", "/push2/" + self.JETON):
            with self.subTest(chemin=chemin):
                self.assertEqual(self.push(chemin=chemin)[0], 404)
        self.assertIsNone(self.boite())

    def test_adresse_inconnue_refusee(self):
        statut, _ = self.requete("POST", "/push", self.LIEN,
                                 {"Authorization": "Bearer " + self.JETON}, hote="autre.exemple")
        self.assertEqual(statut, 403)

    def test_inbox_de_config_env(self):
        cible = self.vault / "ailleurs" / "boite.txt"
        self.ecrire_config('INBOX_TOKEN="%s"\nINBOX="%s"\n' % (self.JETON, cible))
        self.assertEqual(self.push()[0], 202)
        self.assertEqual(cible.read_text(encoding="utf-8"), self.LIEN + "\n")
        self.assertIsNone(self.boite())

    def test_health_avec_bearer_valide_faux_ou_absent(self):
        self.assertEqual(self.requete("GET", "/health", headers={"Authorization": "Bearer " + self.JETON})[0], 200)
        self.assertEqual(self.requete("GET", "/health", headers={"Authorization": "Bearer faux"})[0], 401)
        self.assertEqual(self.requete("GET", "/health", headers={"Authorization": "Bearer "})[0], 401)
        self.assertEqual(self.requete("GET", "/health")[0], 200)

    def test_health_bearer_sans_inbox_token_configure(self):
        self.ecrire_config("NOM=\"x\"\n")
        self.assertEqual(self.requete("GET", "/health", headers={"Authorization": "Bearer x"})[0], 401)
        self.assertEqual(self.requete("GET", "/health")[0], 200)

    def test_le_jeton_n_apparait_dans_aucune_reponse(self):
        for resultat in (self.push(), self.push(bearer="faux"), self.push("rien"),
                         self.requete("GET", "/health", headers={"Authorization": "Bearer " + self.JETON})):
            self.assertNotIn(self.JETON, resultat[1])


class MessagesLangue(unittest.TestCase):
    """Les textes renvoyés au client suivent LANGUE_INTERFACE ; les codes et statuts ne bougent pas."""

    JETON = ServeurPush.JETON
    LIEN = ServeurPush.LIEN
    setUp = ServeurPush.setUp
    ecrire_config = ServeurPush.ecrire_config
    requete = ServeurPush.requete
    push = ServeurPush.push

    def erreur(self, env, config=None, chemin="/api/bobine"):
        import json
        if config is not None:
            self.ecrire_config(self.config_base + config)
        with mock.patch.dict(os.environ, env, clear=True):
            statut, corps = self.requete("GET", chemin)
        donnees = json.loads(corps)
        return statut, donnees["code"], donnees["erreur"]

    @property
    def config_base(self):
        return 'INBOX_TOKEN="%s"\n' % self.JETON

    def test_defaut_anglais_sans_variable_ni_config(self):
        self.assertEqual(self.erreur({}), (401, "authentification", "Sign in to Bobine again to continue."))

    def test_francais_par_l_environnement(self):
        self.assertEqual(self.erreur({"LANGUE_INTERFACE": "fr"}),
                         (401, "authentification", "Reconnecte-toi à Bobine pour continuer."))

    def test_francais_par_config_env_relu_a_chaque_requete(self):
        self.assertEqual(self.erreur({}, "LANGUE_INTERFACE=fr\n")[2], "Reconnecte-toi à Bobine pour continuer.")
        self.assertEqual(self.erreur({}, "LANGUE_INTERFACE=en\n")[2], "Sign in to Bobine again to continue.")

    def test_l_environnement_prime_sur_config_env(self):
        self.assertEqual(self.erreur({"LANGUE_INTERFACE": "en"}, "LANGUE_INTERFACE=fr\n")[2],
                         "Sign in to Bobine again to continue.")

    def test_push_en_texte_brut(self):
        with mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "en"}, clear=True):
            self.assertEqual(self.push(bearer="")[1].strip(), "missing or invalid token")
            self.assertEqual(self.push("rien ici")[1].strip(), "no Instagram/TikTok/YouTube/Facebook link recognised")
            statut, texte = self.push()
            self.assertEqual((statut, texte.strip()), (202, "1 link(s) added to the inbox"))
            self.ecrire_config("")
            self.assertEqual(self.push()[1].strip(), "INBOX_TOKEN missing from config.env")
        with mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True):
            self.assertEqual(self.push()[1].strip(), "INBOX_TOKEN absent de config.env")

    def test_aucun_message_du_catalogue_ne_reste_en_francais_en_mode_anglais(self):
        import generate_page
        for fr, en in generate_page.TRADUCTIONS_EN.items():
            self.assertNotEqual(en, "", fr)
        for message in ("Origine refusée.", "Cette adresse n'est pas autorisée.", "Ouvre Bobine depuis son adresse habituelle.",
                        page_server.DESACTIVE, "Patiente un instant avant de réessayer.",
                        "Ton profil est trop long : garde l'essentiel en " + str(page_server.TAILLE_MAX_PROFIL) + " caractères maximum.",
                        "Le profil n'est pas lisible.", "Cette fiche est introuvable.",
                        "Une ligne qui commence par # serait ignorée par Bobine. Retire ce # ou place-le plus loin dans la phrase."):
            self.assertIn(message, generate_page.TRADUCTIONS_EN, message)
            self.assertNotEqual(generate_page.traduire(message, "en"), message)
            self.assertEqual(generate_page.traduire(message, "fr"), message)

    def test_entete_du_profil_dans_la_langue(self):
        with mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "en"}, clear=True):
            self.assertTrue(page_server.entete_profil(self.vault).startswith("# Your Bobine profile (optional)."))
        with mock.patch.dict(os.environ, {"LANGUE_INTERFACE": "fr"}, clear=True):
            self.assertEqual(page_server.entete_profil(self.vault), page_server.ENTETE_PROFIL)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""inbox_server.py — reçois des liens par HTTP et dépose-les dans inbox.txt.

Pensé pour un serveur : depuis ton téléphone, un raccourci, ou n'importe où,
tu envoies un lien par une requête POST — il atterrit dans la boîte de
réception de Bobine, que la relève lit dès qu'il arrive (au plus tard toutes
les 15 minutes, en filet de sécurité).

    curl -X POST -H "Authorization: Bearer MONJETON" \\
         -d 'https://www.instagram.com/reel/Cxyz123AbCd/' http://127.0.0.1:8785/push

Le jeton : donne-le avec --token, ou mets INBOX_TOKEN=… dans config.env.
Par défaut, le serveur écoute sur 127.0.0.1 (visible de la machine seule).
Pour l'utiliser à distance, passe par ton tunnel/proxy habituel (Cloudflare
Tunnel, Caddy, Tailscale…) — n'expose jamais ce port en clair sur internet.

Routes :
    GET  /            petite page d'info (sans secret)
    GET  /health      ok
    POST /push        corps = texte ; les liens Instagram/TikTok/YouTube/Facebook sont
                      extraits et ajoutés à inbox.txt (jeton requis)

Usage :
    python3 inbox_server.py --vault ~/Bobine --token … [--port 8785] [--bind 127.0.0.1]
"""

import argparse
import hmac
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Fonctions pures partagées avec page_server.py : une seule source (ingest.py).
from ingest import MOTIF_LIEN, extraire_texte, jeton_de_config, liens_du_corps, masquer_jeton  # noqa: F401
# Langue de l'interface (LANGUE_INTERFACE) : un seul helper, celui de generate_page.py.
from generate_page import langue_interface, traduire  # noqa: E402


def langue_boite(vault=None):
    """« en » ou « fr » : environnement, puis config.env du script et du vault."""
    dossiers = [Path(__file__).resolve().parent] + ([vault] if vault else [])
    return langue_interface(*dossiers)

TAILLE_MAX_CORPS = 16 * 1024   # 16 Ko : largement assez pour quelques liens
DELAI_LECTURE = 15             # secondes : un client trop lent est déconnecté


def ajouter_a_la_boite(inbox, liens):
    """Ajoute les liens à la boîte (en ajout seul). Retourne le nombre écrit."""
    if not liens:
        return 0
    inbox = Path(inbox)
    inbox.parent.mkdir(parents=True, exist_ok=True)
    with inbox.open("a", encoding="utf-8") as f:
        for lien in liens:
            f.write(lien + "\n")
    return len(liens)


class BoiteHandler(BaseHTTPRequestHandler):
    server_version = "bobine-inbox/0.1"
    timeout = DELAI_LECTURE

    def log_message(self, format, *args):  # noqa: A002 (signature imposée)
        """Journal de chaque requête, jeton masqué (le journal systemd est
        souvent lisible plus largement que config.env)."""
        sys.stderr.write("%s - - [%s] %s\n" % (
            self.address_string(), self.log_date_time_string(),
            masquer_jeton(format % args)))

    def _tr(self, texte_fr):
        """Texte dans la langue de l'interface, relue à chaque réponse."""
        return traduire(texte_fr, langue_boite(getattr(self.server, "vault", None)))

    def _repondre(self, code, texte):
        corps = (texte + "\n").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _jeton(self, chemin, requete):
        """Jeton accepté : « Authorization: Bearer … », « /push/JETON » ou « ?token=… »."""
        entete = self.headers.get("Authorization", "")
        if entete.startswith("Bearer "):
            return entete[len("Bearer "):].strip()
        if chemin.startswith("/push/"):
            return unquote(chemin[len("/push/"):])
        for morceau in requete.split("&"):
            nom, _, valeur = morceau.partition("=")
            if nom == "token":
                return unquote(valeur)
        return ""

    def do_GET(self):
        chemin = urlsplit(self.path).path
        if chemin in ("/", "/index.html"):
            self._repondre(200, self._tr("Bobine \u2014 boîte à liens.\n"
                                         "Dépose un lien :  POST /push  (jeton requis)"))
        elif chemin == "/health":
            # Sans en-tête Bearer : vivant (200). Avec : teste vraiment le jeton.
            entete = self.headers.get("Authorization", "")
            if not entete.startswith("Bearer "):
                self._repondre(200, "ok")
            else:
                fourni = entete[len("Bearer "):].strip()
                if fourni and hmac.compare_digest(fourni.encode(), self.server.jeton.encode()):
                    self._repondre(200, "ok")
                else:
                    self._repondre(401, self._tr("jeton manquant ou invalide"))
        else:
            self._repondre(404, self._tr("inconnu"))

    def do_POST(self):
        morceaux = urlsplit(self.path)
        chemin = morceaux.path
        if chemin != "/push" and not chemin.startswith("/push/"):
            self._repondre(404, self._tr("inconnu \u2014 utilise POST /push"))
            return

        jeton = self._jeton(chemin, morceaux.query)
        if not jeton or not hmac.compare_digest(jeton.encode(), self.server.jeton.encode()):
            self._repondre(401, self._tr("jeton manquant ou invalide"))
            return

        try:
            taille = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            taille = 0
        if taille <= 0 or taille > TAILLE_MAX_CORPS:
            print(self._tr("POST /push \u2014 refusé : corps absent ou trop grand (Content-Length: %s)") % (self.headers.get("Content-Length"),), flush=True)
            self._repondre(400, self._tr("corps vide ou trop grand"))
            return

        corps = self.rfile.read(taille).decode("utf-8", errors="ignore")
        liens = liens_du_corps(corps)
        if not liens:
            print(self._tr("POST /push \u2014 refusé : aucun lien reconnu dans %d octets reçus : %r") % (len(corps), corps[:120]), flush=True)
            self._repondre(400, self._tr("aucun lien Instagram/TikTok/YouTube/Facebook reconnu"))
            return

        nombre = ajouter_a_la_boite(self.server.inbox, liens)
        print(self._tr("%s \u2014 %d lien(s) ajouté(s) à %s") % (self.client_address[0], nombre, self.server.inbox), flush=True)
        self._repondre(202, self._tr("%d lien(s) ajouté(s) à la boîte") % nombre)


def main():
    avant = langue_boite()   # l'aide s'affiche avant de connaître --vault
    ap = argparse.ArgumentParser(description=traduire("Bobine \u2014 boîte à liens par HTTP.", avant))
    ap.add_argument("--vault", default=str(Path(__file__).resolve().parent),
                    help=traduire("dossier du vault (défaut : le dossier de ce script)", avant))
    ap.add_argument("--inbox", default=None,
                    help=traduire("fichier boîte (défaut : VAULT/inbox.txt)", avant))
    ap.add_argument("--token", default=None,
                    help=traduire("jeton attendu (défaut : INBOX_TOKEN de config.env)", avant))
    ap.add_argument("--port", type=int, default=8785)
    ap.add_argument("--bind", default="127.0.0.1")
    args = ap.parse_args()

    vault = Path(args.vault).expanduser().resolve()
    inbox = Path(args.inbox).expanduser() if args.inbox else vault / "inbox.txt"

    jeton = args.token or jeton_de_config(vault, Path(__file__).resolve().parent)
    if not jeton:
        langue = langue_boite(vault)
        print(traduire("Il faut un jeton : --token MONJETON, ou INBOX_TOKEN=… dans config.env.", langue))
        print(traduire("Pour en fabriquer un :  openssl rand -hex 16", langue))
        return 1

    serveur = ThreadingHTTPServer((args.bind, args.port), BoiteHandler)
    serveur.jeton = jeton
    serveur.inbox = inbox
    serveur.vault = vault
    print(traduire("Bobine \u2014 boîte à liens : POST http://%s:%d/push  →  %s", langue_boite(vault)) % (args.bind, args.port, inbox))
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

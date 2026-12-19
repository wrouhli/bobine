#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bobine : état du vault en une sortie lisible (lecture seule).

Usage :
  ./statut.sh                     # le vault de ce dossier (ou VAULT de config.env)
  ./statut.sh --vault ~/Bobine    # un autre vault

Rien n'est créé ni modifié : ni dans le vault (pas même logs/), ni ailleurs.
Aucune valeur de clé ou de jeton n'est affichée, seulement leur présence.
Code de sortie 0 en lecture normale, même si le vault est vide ou incomplet.
"""

import sys

# Lecture seule absolue : sans cela, importer enrichir.py ou ingest.py écrirait
# un dossier __pycache__ à côté d'eux, donc dans le vault quand c'est le même dossier.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrichir import MARQUEUR_ATTENTE, charger_config, resoudre_fournisseur  # noqa: E402
from ingest import masquer_jeton  # noqa: E402

ETIQUETTE_LAUNCHD = "com.bobine.watch"
UNITES_SYSTEMD = ("bobine-watch.timer", "bobine-watch.path")
NB_ECHECS = 5
LARGEUR_MESSAGE = 110
DELAI_COMMANDE = 5  # secondes : une commande de lecture qui traîne est abandonnée

# Chaque phrase visible existe dans les deux langues : (français, anglais).
TEXTES = {
    "titre": ("Bobine : état du vault", "Bobine: vault status"),
    "vault": ("Vault", "Vault"),
    "dossier": ("Dossier", "Folder"),
    "reveil": ("Réveil", "Schedule"),
    "releve": ("Dernière relève", "Last run"),
    "fiches": ("Fiches indexées", "Indexed cards"),
    "attente": ("Résumés en attente", "Summaries pending"),
    "cle": ("Clé de résumés", "Summary key"),
    "echecs": ("Échecs récents", "Recent failures"),
    "fichiers": ("Fichiers", "Files"),
    "cle_oui": ("présente", "present"),
    "cle_non": ("absente (les vidéos sont enregistrées, sans résumé)",
                "absent (videos are saved, without summaries)"),
    "aucune_fiche": ("aucune fiche", "no cards"),
    "aucune_releve": ("aucune relève", "no run yet"),
    "aucun_echec": ("aucun", "none"),
    "journal_illisible": ("journal.json illisible", "journal.json unreadable"),
    "absent": ("absent", "missing"),
    "il_y_a": ("il y a {d}", "{d} ago"),
    "min": ("{n} min", "{n} min"),
    "heures": ("{n} h", "{n} h"),
    "jours": ("{n} j", "{n} d"),
    "a_l_instant": ("à l'instant", "just now"),
    "reveil_launchd_actif": ("actif (launchd, {nom})", "active (launchd, {nom})"),
    "reveil_launchd_inactif": ("inactif : installé mais non chargé (launchd, {nom})",
                               "inactive: installed but not loaded (launchd, {nom})"),
    "reveil_absent": ("non installé", "not installed"),
    "reveil_systemd_actif": ("actif (systemd, minuteur toutes les 15 min)",
                             "active (systemd, timer every 15 min)"),
    "reveil_systemd_inactif": ("inactif : installé mais arrêté (systemd)",
                               "inactive: installed but stopped (systemd)"),
    "reveil_cron": ("actif (cron, toutes les 15 min)", "active (cron, every 15 min)"),
    "reveil_cron_autre": ("actif (cron, {expr})", "active (cron, {expr})"),
    "reveil_autre": ("non installé pour ce dossier (le réveil lance un autre dossier Bobine)",
                     "not installed for this folder (the schedule runs another Bobine folder)"),
    "reveil_inconnu": ("état inconnu sur cette plateforme", "state unknown on this platform"),
    "surveille_actif": (", surveillance de la boîte de liens active",
                        ", link inbox watcher active"),
    "vault_introuvable": ("Dossier introuvable : {chemin}", "Folder not found: {chemin}"),
    "essai": ("essai du {jour}", "tried {jour}"),
    "echecs_total": ("{n} au total, les {k} plus récents :", "{n} in total, the {k} most recent:"),
    "echecs_total_un": ("{n} au total :", "{n} in total:"),
}


def t(cle, langue, **valeurs):
    francais, anglais = TEXTES[cle]
    return (francais if langue == "fr" else anglais).format(**valeurs)


# ------------------------------------------------------------ configuration

def dossier_du_script():
    return Path(__file__).resolve().parent


def chemin_utilisateur(texte):
    """~ et $HOME développés, comme les veilleurs."""
    texte = texte.replace("${HOME}", str(Path.home())).replace("$HOME", str(Path.home()))
    return Path(texte).expanduser()


def choisir_vault(argument, script_dir, cfg):
    if argument:
        return chemin_utilisateur(argument)
    if cfg.get("VAULT"):
        return chemin_utilisateur(cfg["VAULT"])
    return script_dir


def choisir_langue(cfg, environ=None):
    environ = os.environ if environ is None else environ
    valeur = (environ.get("LANGUE_INTERFACE") or cfg.get("LANGUE_INTERFACE") or "en")
    return "fr" if valeur.strip().lower()[:2] == "fr" else "en"


# ------------------------------------------------------------ lecture du vault

def lire_index(chemin):
    """(nombre de fiches, nombre de résumés en attente). Même règle que
    generate_page.py : une entrée « ### … », en attente si son premier
    « - contenu : » commence par le marqueur."""
    if not chemin.is_file():
        return 0, 0
    total = attente = 0
    contenu_vu = False
    for ligne in chemin.read_text(encoding="utf-8", errors="replace").splitlines():
        ligne = ligne.strip()
        if ligne.startswith("### "):
            if ligne[4:].strip():
                total += 1
                contenu_vu = False
            else:
                contenu_vu = True  # entrée sans titre : ignorée, comme lire_index
        elif total and not contenu_vu and ligne.startswith("- contenu :"):
            contenu_vu = True
            if ligne[len("- contenu :"):].strip().startswith(MARQUEUR_ATTENTE):
                attente += 1
    return total, attente


def derniere_releve(chemin):
    """Horodatage de la dernière ligne « ---- <date> (tiret cadratin) réveil », ou None."""
    if not chemin.is_file():
        return None
    modele = re.compile(r"^---- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \u2014 réveil")
    trouve = None
    with open(chemin, encoding="utf-8", errors="replace") as flux:
        for ligne in flux:
            correspondance = modele.match(ligne)
            if correspondance:
                trouve = correspondance.group(1)
    return trouve


def lire_echecs(chemin):
    """(total des échecs, les NB_ECHECS plus récents, journal lisible ?).

    Chaque échec : {lien, jour, erreur}, lien et message sans jeton."""
    if not chemin.is_file():
        return 0, [], True
    try:
        journal = json.loads(chemin.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return 0, [], False
    if not isinstance(journal, dict):
        return 0, [], False
    echecs = []
    for ordre, (lien, entree) in enumerate(journal.items()):
        if not isinstance(entree, dict) or entree.get("statut") != "echec":
            continue
        erreur = " ".join(str(entree.get("erreur") or "").split())
        echecs.append({
            "ordre": ordre,
            "lien": masquer_jeton(str(lien)),
            "jour": str(entree.get("essai_le") or ""),
            "erreur": masquer_jeton(erreur),
        })
    echecs.sort(key=lambda e: (e["jour"], e["ordre"]), reverse=True)
    return len(echecs), echecs[:NB_ECHECS], True


def a_une_cle(cfg):
    """La clé de résumés est-elle configurée ? Jamais sa valeur."""
    return resoudre_fournisseur(cfg)[0] is not None


# ------------------------------------------------------------ état du réveil

def executer(commande):
    """(code de sortie, sortie) d'une commande de lecture ; (None, "") si elle
    est absente, trop lente ou en erreur. Remplaçable dans les tests."""
    try:
        res = subprocess.run(commande, capture_output=True, text=True,
                             timeout=DELAI_COMMANDE, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return res.returncode, res.stdout or ""


def lance_un_autre_dossier(fichier, script_dir):
    """Vrai si le fichier du réveil existe, est lisible, et ne cite pas ce dossier."""
    try:
        return str(script_dir) not in fichier.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def reveil_mac(executeur, home, uid, script_dir):
    """'actif', 'inactif', 'absent' ou 'autre' (un autre dossier) pour com.bobine.watch."""
    code, _ = executeur(["launchctl", "print", f"gui/{uid}/{ETIQUETTE_LAUNCHD}"])
    if code is None or code != 0:
        # Anciens macOS : « launchctl list <étiquette> ».
        code, _ = executeur(["launchctl", "list", ETIQUETTE_LAUNCHD])
    plist = Path(home) / "Library" / "LaunchAgents" / f"{ETIQUETTE_LAUNCHD}.plist"
    if code == 0:
        return ("autre" if lance_un_autre_dossier(plist, script_dir) else "actif"), None
    return ("inactif" if plist.is_file() else "absent"), None


def expression_cron(sortie, script_dir):
    """Les 5 champs de la ligne cron (non commentée) qui lance le veilleur de
    ce dossier, ou None."""
    for ligne in sortie.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        if ("watch-linux.sh" in ligne or "watch.sh" in ligne) and str(script_dir) in ligne:
            champs = ligne.split(None, 5)
            if len(champs) >= 6:
                return " ".join(champs[:5])
    return None


def reveil_linux(executeur, home, script_dir):
    """('actif'|'inactif'|'absent'|'cron', détail) : systemd d'abord, puis cron."""
    dossier_unites = Path(home) / ".config" / "systemd" / "user"
    etats = {}
    for unite in UNITES_SYSTEMD:
        code, sortie = executeur(["systemctl", "--user", "is-active", unite])
        etats[unite] = sortie.strip() if code is not None else ""
    if etats["bobine-watch.timer"] == "active":
        if lance_un_autre_dossier(dossier_unites / "bobine-watch.service", script_dir):
            return "autre", None
        return "actif", {"surveille": etats["bobine-watch.path"] == "active"}
    if (dossier_unites / "bobine-watch.timer").is_file():
        return "inactif", None
    code, sortie = executeur(["crontab", "-l"])
    if code == 0:
        expression = expression_cron(sortie, script_dir)
        if expression:
            return "cron", {"expression": expression}
    return "absent", None


def etat_reveil(plateforme, executeur, home, script_dir):
    """Le réveil, sous forme (état, détail) ; l'état est une clé neutre."""
    if plateforme == "darwin":
        return reveil_mac(executeur, home, os.getuid(), script_dir)
    if plateforme.startswith("linux"):
        return reveil_linux(executeur, home, script_dir)
    return "inconnu", None


def phrase_reveil(plateforme, etat, detail, langue):
    if etat == "actif" and plateforme == "darwin":
        return t("reveil_launchd_actif", langue, nom=ETIQUETTE_LAUNCHD)
    if etat == "inactif" and plateforme == "darwin":
        return t("reveil_launchd_inactif", langue, nom=ETIQUETTE_LAUNCHD)
    if etat == "actif":
        phrase = t("reveil_systemd_actif", langue)
        if detail and detail.get("surveille"):
            phrase += t("surveille_actif", langue)
        return phrase
    if etat == "inactif":
        return t("reveil_systemd_inactif", langue)
    if etat == "cron":
        expression = detail["expression"]
        if expression == "*/15 * * * *":
            return t("reveil_cron", langue)
        return t("reveil_cron_autre", langue, expr=expression)
    if etat == "absent":
        return t("reveil_absent", langue)
    if etat == "autre":
        return t("reveil_autre", langue)
    return t("reveil_inconnu", langue)


# ------------------------------------------------------------ rendu

def duree_depuis(horodatage, maintenant, langue):
    try:
        passe = datetime.strptime(horodatage, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    minutes = int((maintenant - passe).total_seconds() // 60)
    if minutes < 0:
        return ""
    if minutes < 1:
        return t("a_l_instant", langue)
    if minutes < 60:
        duree = t("min", langue, n=minutes)
    elif minutes < 60 * 48:
        duree = t("heures", langue, n=minutes // 60)
    else:
        duree = t("jours", langue, n=minutes // (60 * 24))
    return t("il_y_a", langue, d=duree)


def tronquer(texte, largeur=LARGEUR_MESSAGE):
    return texte if len(texte) <= largeur else texte[:largeur - 1].rstrip() + "…"


def construire_rapport(vault, script_dir, cfg, langue, plateforme, executeur, home, maintenant):
    """Les lignes du rapport. Aucune écriture, aucune valeur secrète."""
    chemin_log = vault / "logs" / "watch.log"
    chemin_index = vault / "index.md"
    nom = cfg.get("NOM") or "Bobine"

    etat, detail = etat_reveil(plateforme, executeur, home, script_dir)
    fiches, attente = lire_index(chemin_index)
    releve = derniere_releve(chemin_log)
    total_echecs, echecs, journal_ok = lire_echecs(vault / "journal.json")

    def ligne(cle, valeur):
        return f"  {t(cle, langue):<20}{valeur}"

    sortie = [t("titre", langue), ""]
    sortie.append(ligne("vault", nom))
    sortie.append(ligne("dossier", str(vault)))
    sortie.append(ligne("reveil", phrase_reveil(plateforme, etat, detail, langue)))
    if releve:
        age = duree_depuis(releve, maintenant, langue)
        sortie.append(ligne("releve", releve + (f" ({age})" if age else "")))
    else:
        sortie.append(ligne("releve", t("aucune_releve", langue)))
    sortie.append(ligne("fiches", str(fiches) if fiches else f"0 ({t('aucune_fiche', langue)})"))
    sortie.append(ligne("attente", str(attente)))
    sortie.append(ligne("cle", t("cle_oui" if a_une_cle(cfg) else "cle_non", langue)))

    if not journal_ok:
        sortie.append(ligne("echecs", t("journal_illisible", langue)))
    elif not total_echecs:
        sortie.append(ligne("echecs", t("aucun_echec", langue)))
    else:
        cle_total = "echecs_total" if total_echecs > len(echecs) else "echecs_total_un"
        sortie.append(ligne("echecs", t(cle_total, langue, n=total_echecs, k=len(echecs))))
        for echec in echecs:
            jour = echec["jour"] or "?"
            message = tronquer(echec["erreur"]) if echec["erreur"] else "-"
            sortie.append(f"    {jour}  {echec['lien']}")
            sortie.append(f"      {message}")

    sortie.append("")
    sortie.append(f"  {t('fichiers', langue)}")
    for etiquette, chemin in (("watch.log", chemin_log), ("index.md", chemin_index)):
        suite = "" if chemin.is_file() else f"  ({t('absent', langue)})"
        sortie.append(f"    {etiquette:<10}{chemin}{suite}")
    return sortie


def main(argv=None, executeur=None, plateforme=None, home=None, maintenant=None):
    parseur = argparse.ArgumentParser(description="Bobine : état du vault (lecture seule).")
    parseur.add_argument("--vault", help="dossier du vault (défaut : ce dossier, ou VAULT de config.env)")
    args = parseur.parse_args(argv)

    script_dir = dossier_du_script()
    cfg = charger_config(script_dir)
    vault = choisir_vault(args.vault, script_dir, cfg)
    if vault != script_dir:
        cfg = {**cfg, **charger_config(vault)}
    langue = choisir_langue(cfg)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not vault.is_dir():
        print(t("vault_introuvable", langue, chemin=vault), file=sys.stderr)
        return 2

    rapport = construire_rapport(
        vault, script_dir, cfg, langue,
        plateforme or sys.platform,
        executeur or executer,
        home or Path.home(),
        maintenant or datetime.now())
    print("\n".join(rapport))
    return 0


if __name__ == "__main__":
    sys.exit(main())

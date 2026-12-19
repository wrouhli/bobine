#!/bin/bash
# Bobine — installation et configuration sous Linux (serveur ou bureau).
# Usage : place-toi dans le dossier téléchargé, puis :  ./install-linux.sh
#
# Principe : on choisit le nom du vault et son emplacement, l'installation
# copie tout là-bas — le dossier téléchargé pourra ensuite être supprimé.
#
# Différences avec la version macOS : apt au lieu de Homebrew, un minuteur
# systemd au lieu de launchd, une boîte de réception locale au lieu d'iCloud.

set -u

DEPOT="$(cd "$(dirname "$0")" && pwd)"   # le dossier téléchargé (d'où on lance l'installation)
SCRIPT_DIR="$DEPOT"

# ----------------------------------------------------------- couleurs & aides
if [ -t 1 ]; then
  FONCE=$'\033[2m'; GRAS=$'\033[1m'; VERT=$'\033[1;32m'
  JAUNE=$'\033[1;33m'; VIOLET=$'\033[1;35m'; CYAN=$'\033[1;36m'; FIN=$'\033[0m'
else
  FONCE=""; GRAS=""; VERT=""; JAUNE=""; VIOLET=""; CYAN=""; FIN=""
fi

# Langue de l'interface : en (défaut) ou fr. Elle se choisit à la première question
# (choisir_langue) et s'écrit dans config.env (LANGUE_INTERFACE). T "texte fr" "texte en"
# affiche le texte de la langue choisie ; D est le tiret cadratin des textes français.
D=$'\xe2\x80\x94'
T() { if [ "${LANGUE_INTERFACE:-en}" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
oui_non() { if [ "$1" = oui ]; then T "oui" "yes"; else T "non" "no"; fi; }   # valeurs internes oui/non, affichées dans la langue choisie

ok()    { printf "  ${VERT}✓${FIN} %s\n" "$1"; }
etape() { printf "\n${VIOLET}${GRAS}  ── %s${FIN}\n" "$1"; }
note()  { printf "  ${FONCE}%s${FIN}\n" "$1"; }
avis()  { printf "  ${JAUNE}⚠${FIN}  %s\n" "$1"; }

affiche() { printf '%s' "${1/#$HOME/~}"; }   # affiche les chemins avec un ~

nettoie() {  # retire les espaces au début et à la fin
  local s="$1" t
  while :; do
    t="$s"
    s="${s# }"; s="${s% }"
    [ "$s" = "$t" ] && break
  done
  printf '%s' "$s"
}

question() {  # $1 = texte, $2 = défaut ; la réponse est renvoyée sur stdout
  local reponse
  {
    printf "  ${CYAN}➜${FIN} %s" "$1"
    if [ -n "${2:-}" ]; then printf " ${FONCE}[%s]${FIN}" "$2"; fi
    printf " : "
  } >&2   # le texte de la question sur stderr : seule la réponse doit être capturée
  read -r reponse || true
  if [ -z "$reponse" ]; then reponse="${2:-}"; fi
  printf '%s' "$reponse"
}

confirmer() {  # $1 = texte, $2 = défaut (o/n) ; renvoie vrai si oui
  local defaut="${2:-o}" invite reponse
  if [ "$defaut" = "o" ]; then invite="$(T "O/n" "Y/n")"; else invite="$(T "o/N" "y/N")"; fi
  printf "  ${CYAN}➜${FIN} %s ${FONCE}[%s]${FIN} : " "$1" "$invite" >&2
  read -r reponse || true
  if [ -z "$reponse" ]; then reponse="$defaut"; fi
  case "$reponse" in
    o|O|oui|Oui|OUI|y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

choisir_langue() {  # première question, bilingue : en par défaut, fr si demandé
  local reponse defaut="en"
  if [ -z "${LANGUE_INTERFACE:-}" ] && [ -f "$DEPOT/config.env" ]; then
    LANGUE_INTERFACE="$(grep -m1 '^LANGUE_INTERFACE=' "$DEPOT/config.env" 2>/dev/null | cut -d= -f2- | tr -d '"' || true)"
  fi
  if [ "${LANGUE_INTERFACE:-}" = fr ]; then defaut="fr"; fi
  printf "\n  ${CYAN}➜${FIN} Language / Langue ${FONCE}[%s]${FIN} : " "$(printf '%s' "$defaut" | tr '[:lower:]' '[:upper:]')" >&2
  read -r reponse || true
  reponse="$(nettoie "$(printf '%s' "$reponse" | tr '[:upper:]' '[:lower:]')")"
  case "${reponse:-$defaut}" in
    fr|f|francais|français|french) LANGUE_INTERFACE="fr" ;;
    *) LANGUE_INTERFACE="en" ;;
  esac
  export LANGUE_INTERFACE
}

secret() {  # $1 = texte ; lit sans afficher (pour la clé API)
  local reponse
  {
    printf "  ${CYAN}➜${FIN} %s\n" "$1"
    printf "  ${FONCE}%s${FIN}\n  > " "$(T "(colle ta clé puis Entrée $D elle ne s'affichera pas)" "(paste your key, then press Enter. It will not be displayed)")"
  } >&2
  read -rs reponse || true
  printf "\n" >&2
  printf '%s' "$reponse"
}

# ------------------------------------- dépendances et réveils (même code Mac et Linux)
# Ce bloc est identique, octet pour octet, dans install.sh et linux/install-linux.sh
# (vérifié par tests/test_installation.py). Les détails techniques vont dans
# logs/install.log ; les messages affichés restent simples.

# Installe requirements.txt dans .venv. L'appelant redirige tout vers
# logs/install.log. Méthode, dans cet ordre :
#   a) .venv/bin/pip (cas habituel) ;
#   b) .venv/bin/python -m pip (pip présent sans son raccourci) ;
#   c) uv pip, si uv est installé (un environnement créé par uv n'a pas de pip) ;
#   d) python -m ensurepip pour ajouter pip, puis b).
# ensurepip n'a pas d'option -q : sa sortie va simplement dans le journal.
# La méthode retenue est notée en tête du journal.
installer_dependances() {
  local py=.venv/bin/python rc
  if [ -x .venv/bin/pip ]; then
    echo "$(T "Bobine : installation avec .venv/bin/pip" "Bobine: installing with .venv/bin/pip")"
    .venv/bin/pip install --upgrade pip -q &&
      .venv/bin/pip install -q -r requirements.txt
  elif "$py" -m pip --version >/dev/null 2>&1; then
    echo "$(T "Bobine : installation avec .venv/bin/python -m pip" "Bobine: installing with .venv/bin/python -m pip")"
    "$py" -m pip install --upgrade pip -q &&
      "$py" -m pip install -q -r requirements.txt
  elif command -v uv >/dev/null 2>&1; then
    echo "$(T "Bobine : pas de pip dans .venv, installation avec uv pip ($(command -v uv))" "Bobine: no pip in .venv, installing with uv pip ($(command -v uv))")"
    uv pip install --python "$py" -q -r requirements.txt
  else
    echo "$(T "Bobine : ni pip ni uv, ajout de pip avec python -m ensurepip puis python -m pip" "Bobine: neither pip nor uv found, adding pip with python -m ensurepip then python -m pip")"
    "$py" -m ensurepip --upgrade &&
      "$py" -m pip install --upgrade pip -q &&
      "$py" -m pip install -q -r requirements.txt
  fi
  rc=$?
  if [ "$rc" -ne 0 ]; then echo "$(T "Bobine : échec de l'installation des dépendances (code $rc)" "Bobine: dependency installation failed (code $rc)")"; fi
  return "$rc"
}

# Lecture des réveils, en Python (bibliothèque standard seulement). Un réveil est
# un fichier .plist sur Mac (clés ProgramArguments et Label) ou une unité
# .service sous Linux (lignes ExecStart). Un lien symbolique ou un fichier
# illisible n'est jamais reconnu comme relevant ce dossier.
#   lire_reveils examiner FICHIER SCRIPT
#     code 0 si FICHIER lance SCRIPT (même chemin réel), 1 sinon ; dans ce cas,
#     affiche le dossier relevé quand il se lit.
#   lire_reveils anciens DOSSIER SCRIPT EXCLU...
#     liste « fichier<tabulation>nom » des réveils de DOSSIER (même extension que
#     le premier EXCLU, sans les EXCLUS) qui lancent SCRIPT ; nom = Label sur Mac,
#     nom de l'unité sans .service sous Linux.
#   lire_reveils declenche FICHIER UNITE
#     code 0 si le .timer ou le .path FICHIER (fichier ordinaire) déclenche UNITE.
lire_reveils() {
  "${PY:-python3}" - "$@" <<'PYTHON'
import os
import plistlib
import re
import shlex
import sys


def ordinaire(fichier):
    return not os.path.islink(fichier) and os.path.isfile(fichier)


def lire(fichier):
    """(mots, commandes, nom) d'un réveil, ou None s'il est illisible."""
    if not ordinaire(fichier):
        return None
    try:
        if fichier.endswith(".plist"):
            with open(fichier, "rb") as f:
                donnees = plistlib.load(f)
            mots = donnees.get("ProgramArguments") if isinstance(donnees, dict) else None
            if not isinstance(mots, list) or not all(isinstance(m, str) for m in mots):
                return None
            nom = donnees.get("Label")
            return mots, [], nom if isinstance(nom, str) else ""
        home = os.path.expanduser("~")
        mots, commandes = [], []
        with open(fichier, encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if not ligne.startswith("ExecStart="):
                    continue
                commande = re.sub(r"%%|%h", lambda m: "%" if m.group() == "%%" else home,
                                  ligne.split("=", 1)[1].strip())
                try:
                    morceaux = shlex.split(commande)
                except ValueError:
                    morceaux = commande.split()
                if morceaux:
                    morceaux[0] = morceaux[0].lstrip("-@:+!|")
                mots += morceaux
                commandes.append(commande)
        return mots, commandes, os.path.basename(fichier).rsplit(".", 1)[0]
    except Exception:
        return None


def lance(lu, script):
    """Le réveil lu lance-t-il script ? Chemin réel identique, ou chemin cité
    tel quel dans une commande (entre espaces ou guillemets : un chemin avec
    des espaces écrit sans guillemets reste reconnu, sans confondre
    /x/Bobine et /x/Bobine-autre)."""
    mots, commandes = lu[0], lu[1]
    reel = os.path.realpath(script)
    if any(os.path.isabs(m) and os.path.realpath(m) == reel for m in mots):
        return True
    for commande in commandes:
        for chemin in {os.path.abspath(script), reel}:
            debut = commande.find(chemin)
            while debut >= 0:
                fin = debut + len(chemin)
                if ((debut == 0 or commande[debut - 1] in " \t\"'")
                        and (fin == len(commande) or commande[fin] in " \t\"';")):
                    return True
                debut = commande.find(chemin, debut + 1)
    return False


mode = sys.argv[1]
if mode == "examiner":
    fichier, script = sys.argv[2], sys.argv[3]
    lu = lire(fichier)
    if lu and lance(lu, script):
        sys.exit(0)
    if lu:
        for mot in lu[0]:
            if os.path.isabs(mot) and os.path.basename(mot) == os.path.basename(script):
                print(os.path.dirname(mot))
                break
    sys.exit(1)
elif mode == "anciens":
    dossier, script, exclus = sys.argv[2], sys.argv[3], sys.argv[4:]
    extension = os.path.splitext(exclus[0])[1]
    try:
        noms = sorted(os.listdir(dossier))
    except OSError:
        noms = []
    for nom in noms:
        if not nom.endswith(extension) or nom in exclus or "\t" in nom or "\n" in nom:
            continue
        fichier = os.path.join(dossier, nom)
        lu = lire(fichier)
        if lu and lu[2] and "\t" not in lu[2] and "\n" not in lu[2] and lance(lu, script):
            print(fichier + "\t" + lu[2])
elif mode == "declenche":
    fichier, unite = sys.argv[2], sys.argv[3]
    if not ordinaire(fichier):
        sys.exit(1)
    try:
        with open(fichier, encoding="utf-8") as f:
            lignes = [ligne.strip() for ligne in f]
    except Exception:
        sys.exit(1)
    cibles = [ligne.split("=", 1)[1].strip() for ligne in lignes if ligne.startswith("Unit=")]
    defaut = os.path.basename(fichier).rsplit(".", 1)[0] + ".service"
    sys.exit(0 if set(cibles or [defaut]) == {unite} else 1)
else:
    sys.exit(2)
PYTHON
}

# Avant d'écrire le réveil de Bobine : s'il existe déjà et relève un AUTRE dossier
# (ou s'il ne se lit pas, ou si c'est un lien symbolique), on demande avant de le
# remplacer. Le même dossier : remplacement sans question.
# Code 0 : on peut écrire le réveil ; 1 : on n'y touche pas.
reveil_libre() {  # $1 = fichier du réveil de Bobine, $2 = script relevé par ce dossier
  local autre
  if [ ! -e "$1" ] && [ ! -L "$1" ]; then return 0; fi
  if autre="$(lire_reveils examiner "$1" "$2" 2>/dev/null)"; then return 0; fi
  if [ -z "$autre" ]; then autre="$(T "dossier inconnu" "unknown folder")"; else autre="$(affiche "$autre")"; fi
  avis "$(T "Un réveil existe déjà pour un autre dossier Bobine ($autre)." "A scheduled job already exists for another Bobine folder ($autre).")"
  if confirmer "$(T "Le remplacer par celui de ce dossier ?" "Replace it with the one from this folder?")" "n"; then
    return 0
  fi
  note "$(T "D'accord, on n'y touche pas : ce dossier n'aura pas de réveil automatique." "OK, leaving it alone: this folder will have no automatic schedule.")"
  note "$(T "Tu pourras relancer l'installation plus tard pour changer d'avis." "You can run the installer again later if you change your mind.")"
  return 1
}

# Le dossier de sauvegarde de ce passage : celui de la mise à jour s'il est déjà
# choisi, sinon un nouveau (horodaté, rendu unique au besoin). Jamais supprimé.
dossier_anciens_reveils() {
  local horodatage n=1
  if [ -z "${SAUVEGARDE:-}" ]; then
    horodatage="$(date '+%Y%m%d-%H%M')"
    SAUVEGARDE="$SCRIPT_DIR/.bobine-sauvegarde-$horodatage"
    while [ -e "$SAUVEGARDE" ] || [ -L "$SAUVEGARDE" ]; do
      n=$((n + 1)); SAUVEGARDE="$SCRIPT_DIR/.bobine-sauvegarde-$horodatage-$n"
    done
  fi
  mkdir -p "$SAUVEGARDE/anciens-reveils" 2>/dev/null
}

ranger_fichier_reveil() {  # $1 = fichier mis de côté dans anciens-reveils/ (jamais écrasé)
  local destination="$SAUVEGARDE/anciens-reveils/${1##*/}"
  [ ! -e "$destination" ] && [ ! -L "$destination" ] && mv "$1" "$destination"
}

# Anciens réveils d'un autre nom qui relèvent CE dossier (d'anciennes installations
# en ont un, par exemple com.wahid.vaultwatch) : avec celui de Bobine, ce dossier
# serait relevé deux fois. Pour chacun, on propose de le remplacer ; son fichier
# est rangé dans le dossier de sauvegarde (retirer_ancien_reveil, propre à chaque
# édition). Un réveil qui relève un autre dossier n'est jamais touché.
ranger_anciens_reveils() {  # $1 = dossier des réveils, $2 = script de ce dossier, $3... = réveils de Bobine
  local liste fichier nom
  liste="$(lire_reveils anciens "$@" 2>/dev/null)" || liste=""
  [ -n "$liste" ] || return 0
  # Lecture sur le descripteur 3 : les réponses, elles, viennent du clavier.
  while IFS=$'\t' read -r fichier nom <&3; do
    [ -n "$fichier" ] || continue
    avis "$(T "Un ancien réveil ($nom) relève déjà ce dossier." "An older scheduled job ($nom) already watches this folder.")"
    if confirmer "$(T "Le remplacer par celui de Bobine ?" "Replace it with Bobine's?")" "o"; then
      retirer_ancien_reveil "$fichier" "$nom"
    else
      note "$(T "D'accord, il est gardé : deux réveils relèveront ce dossier." "OK, it is kept: two scheduled jobs will watch this folder.")"
    fi
  done 3<<<"$liste"
}
# ---------------------------------------------- fin du code commun Mac et Linux

# Linux : arrêter une ancienne unité (avec son .timer et son .path du même nom
# s'ils la déclenchent) puis ranger ses fichiers dans le dossier de sauvegarde.
retirer_ancien_reveil() {  # $1 = fichier .service, $2 = nom de l'unité (sans .service)
  local dossier="${1%/*}" type declencheurs="" ranges="oui"
  for type in timer path; do
    if lire_reveils declenche "$dossier/$2.$type" "$2.service" 2>/dev/null; then
      systemctl --user disable --now "$2.$type" 2>/dev/null || true
      declencheurs="$declencheurs $type"
    fi
  done
  systemctl --user disable --now "$2.service" 2>/dev/null || true
  if dossier_anciens_reveils && ranger_fichier_reveil "$1"; then
    for type in $declencheurs; do
      ranger_fichier_reveil "$dossier/$2.$type" || ranges="non"
    done
  else
    ranges="non"
  fi
  systemctl --user daemon-reload 2>/dev/null || true
  if [ "$ranges" = "oui" ]; then
    ok "$(T "Ancien réveil ($2) arrêté, gardé dans ${SAUVEGARDE##*/}/anciens-reveils/" "Old scheduled job ($2) stopped, kept in ${SAUVEGARDE##*/}/anciens-reveils/")"
  else
    avis "$(T "L'ancien réveil ($2) est arrêté, mais ses fichiers n'ont pas pu être rangés : ils restent en place." "The old scheduled job ($2) is stopped, but its files could not be moved aside: they stay in place.")"
  fi
}

choisir_langue

# Page, réglage « Demander » et service de page : logique partagée avec
# activer-demander.sh, desactiver-demander.sh et ouvrir-ma-page.sh.
if [ ! -f "$DEPOT/page-locale.sh" ]; then
  avis "$(T "Il manque le fichier page-locale.sh : télécharge à nouveau Bobine." "The file page-locale.sh is missing: download Bobine again.")"
  exit 1
fi
# shellcheck source=page-locale.sh
. "$DEPOT/page-locale.sh"

# ------------------------------------------------------------------- bannière
printf "\n${CYAN}${GRAS}"
cat <<'BANDEAU'
   ██████╗  ██████╗ ██████╗ ██╗███╗   ██╗███████╗
   ██╔══██╗██╔═══██╗██╔══██╗██║████╗  ██║██╔════╝
   ██████╔╝██║   ██║██████╔╝██║██╔██╗ ██║█████╗
   ██╔══██╗██║   ██║██╔══██╗██║██║╚██╗██║██╔══╝
   ██████╔╝╚██████╔╝██████╔╝██║██║ ╚████║███████║
   ╚═════╝  ╚═════╝ ╚═════╝ ╚═╝╚═╝  ╚═══╝╚══════╝
BANDEAU
printf "${FIN}${FONCE}                  %s Wahid Rouhli${FIN}\n\n" "$(T "par" "by")"
if [ "${LANGUE_INTERFACE:-en}" = fr ]; then
printf "${FIN}   tes vidéos sauvegardées deviennent une base locale, cherchable,\n"
printf "   à toi. Version Linux $D pour un serveur ou un petit VPS.\n"
printf "   ${FONCE}(accepte les propositions par défaut en appuyant sur Entrée)${FIN}\n"
else
printf "${FIN}   your saved videos become a local, searchable base\n"
printf "   that is yours. Linux version: for a server or a small VPS.\n"
printf "   ${FONCE}(accept the default suggestions by pressing Enter)${FIN}\n"
fi

# ---------------------------------------------------------------- 0. plateforme
if [ "$(uname -s)" != "Linux" ]; then
  avis "$(T "Ce script est prévu pour Linux (Debian/Ubuntu ou cousins)." "This script is meant for Linux (Debian/Ubuntu or relatives).")"
  note "$(T "Sur macOS, utilise plutôt l'installeur du projet d'origine (Bobine)." "On macOS, use the original project's installer (Bobine) instead.")"
  if ! confirmer "$(T "Continuer quand même ?" "Continue anyway?")" "n"; then
    exit 1
  fi
fi

# ---------------------------------------------------------------- 1. Python
etape "$(T "1/7 $D Vérification de Python" "1/7 - Checking Python")"
PY=""
for candidat in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidat" >/dev/null 2>&1; then
    version=$("$candidat" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo "0.0")
    maj=${version%%.*}; min=${version#*.}
    if [ "${maj:-0}" -ge 3 ] && [ "${min:-0}" -ge 10 ]; then PY="$candidat"; break; fi
  fi
done
if [ -z "$PY" ]; then
  avis "$(T "Il faut Python 3.10 ou plus récent." "Python 3.10 or newer is required.")"
  note "$(T "Installe-le avec :   sudo apt install python3 python3-venv" "Install it with:   sudo apt install python3 python3-venv")"
  exit 1
fi
ok "$(T "Python : $PY ($("$PY" -V 2>&1))" "Python: $PY ($("$PY" -V 2>&1))")"
if ! "$PY" -c 'import ensurepip' >/dev/null 2>&1; then
  PAQUET_VENV="$("$PY" -c 'import sys; print("python%d.%d-venv" % sys.version_info[:2])' 2>/dev/null || echo python3-venv)"
  avis "$(T "Python est là, mais son module « venv » est incomplet (paquet système manquant)." "Python is there, but its \"venv\" module is incomplete (system package missing).")"
  note "$(T "Installe-le d'abord, puis relance :   sudo apt install $PAQUET_VENV" "Install it first, then run again:   sudo apt install $PAQUET_VENV")"
  exit 1
fi

# ---------------------------------------------------------------- 2. nom du vault
etape "$(T "2/7 $D Le nom de ton vault" "2/7 - Your vault's name")"
NOM_DEFAUT="Bobine"
if [ -f "$DEPOT/config.env" ]; then
  ANCIEN_NOM="$(grep -m1 '^NOM=' "$DEPOT/config.env" 2>/dev/null | cut -d'=' -f2- | tr -d '"' || true)"
  if [ -n "${ANCIEN_NOM:-}" ]; then NOM_DEFAUT="$ANCIEN_NOM"; fi
fi
note "$(T "Il apparaîtra sur ta page et dans tes notifications $D et donnera son nom au dossier par défaut." "It will appear on your page and in your notifications, and it names the default folder.")"
NOM_VAULT="$(question "$(T "Comment veux-tu l'appeler ?" "What do you want to call it?")" "$NOM_DEFAUT")"
NOM_VAULT="$(nettoie "$(printf '%s' "$NOM_VAULT" | tr -d '/"\\')")"
if [ -z "$NOM_VAULT" ]; then NOM_VAULT="Bobine"; fi
ok "$(T "Nom choisi : $NOM_VAULT" "Name chosen: $NOM_VAULT")"

# ---------------------------------------------------------------- 3. emplacement
etape "$(T "3/7 $D Où installer ton vault ?" "3/7 - Where to install your vault?")"
note "$(T "Ton vault, c'est TON dossier : tes fiches, ta page, ta configuration." "Your vault is YOUR folder: your notes, your page, your configuration.")"
note "$(T "Choisis un endroit que tu gardes $D pas le dossier téléchargé (il ne servira plus)." "Pick a place you will keep, not the downloaded folder (it will not be needed any more).")"

DEFAUT_CIBLE="$HOME/$NOM_VAULT"
if [ -f "$DEPOT/config.env" ] || [ -d "$DEPOT/.venv" ]; then
  DEFAUT_CIBLE="$DEPOT"   # on relance l'installation depuis un Bobine existant
fi

CIBLE=""; GARDE=""; essais=0
REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
while [ -z "$CIBLE" ]; do
  essais=$((essais + 1))
  if [ "$essais" -gt 6 ]; then
    avis "$(T "Trop de tentatives $D relance l'installation quand tu veux." "Too many attempts. Run the installer again whenever you like.")"
    exit 1
  fi
  # shellcheck disable=SC2088  # « ~ » littéral tapé par l'utilisateur, développé à la main
  case "$REP" in
    "~")   CIBLE="$HOME" ;;
    "~/"*) CIBLE="$HOME/${REP#\~/}" ;;
    *)     CIBLE="$REP" ;;
  esac
  CIBLE="$(nettoie "${CIBLE%/}")"
  if [ -z "$CIBLE" ]; then CIBLE="$DEFAUT_CIBLE"; fi
  case "$CIBLE" in
    /*) ;;
    *)  avis "$(T "Indique un dossier complet $D par exemple :  ~/MonBobine" "Give a full folder path, for example:  ~/MyBobine")"
        REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
        CIBLE=""; continue ;;
  esac
  if [ "$CIBLE" = "$HOME" ]; then
    avis "$(T "Ça, c'est tout ton dossier personnel $D choisis un dossier dédié (ex. ~/MonBobine)." "That is your whole home folder. Pick a dedicated folder (e.g. ~/MyBobine).")"
    REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
    CIBLE=""; continue
  fi
  if [ "$CIBLE" -ef "$DEPOT" ]; then
    GARDE="oui"   # installé sur place : le dossier téléchargé devient le vault
    break
  fi
  if ! mkdir -p "$CIBLE" 2>/dev/null; then
    avis "$(T "Impossible de créer « $(affiche "$CIBLE") » (droits ?)." "Cannot create \"$(affiche "$CIBLE")\" (permissions?).")"
    REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
    CIBLE=""; continue
  fi
  if ! CONTENU="$(/bin/ls -Aq "$CIBLE" 2>/dev/null)" || [ -n "$CONTENU" ]; then
    if [ -f "$CIBLE/config.env" ] || [ -d "$CIBLE/.venv" ]; then
      # Un Bobine déjà installé ailleurs : on propose de le mettre à jour.
      # Seuls les fichiers programme changent ; fiches, réglages et pages restent intacts.
      if confirmer "$(T "Ce dossier contient déjà un Bobine. Le mettre à jour en gardant tes fiches et tes réglages ?" "This folder already contains a Bobine. Update it, keeping your notes and settings?")" "o"; then
        GARDE="maj"
        break
      fi
      note "$(T "D'accord, on n'y touche pas." "OK, leaving it alone.")"
      REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
      CIBLE=""; continue
    fi
    avis "$(T "Ce dossier contient déjà des fichiers. Choisis un dossier vide pour les protéger." "This folder already contains files. Pick an empty folder to protect them.")"
    REP="$(question "$(T "Emplacement de ton vault" "Location of your vault")" "$(affiche "$DEFAUT_CIBLE")")"
    CIBLE=""; continue
  fi
done

# Copie d'un fichier programme du dépôt vers le vault. Installation neuve : copie
# simple. Mise à jour : un fichier identique est laissé tel quel, un fichier
# différent est d'abord mis de côté dans le dossier de sauvegarde, un lien
# symbolique ou un dossier du même nom n'est jamais écrasé.
SAUVEGARDE=""; REMPLACES=0; AJOUTES=0; SAUVES=0
identiques() {  # $1 et $2 ont-ils exactement le même contenu ?
  if command -v cmp >/dev/null 2>&1; then cmp -s "$1" "$2"; return; fi
  "${PY:-python3}" -c 'import sys; sys.exit(open(sys.argv[1], "rb").read() != open(sys.argv[2], "rb").read())' "$1" "$2" 2>/dev/null
}
installer_fichier() {  # $1 = chemin relatif au dépôt
  local source="$DEPOT/$1" destination="$CIBLE/$1"
  [ -f "$source" ] || return 0
  if [ "$GARDE" = "maj" ]; then
    if [ -L "$destination" ]; then
      avis "$(T "« $1 » est un lien symbolique chez toi : gardé tel quel, pas mis à jour." "\"$1\" is a symbolic link on your side: kept as is, not updated.")"
      return 0
    fi
    if [ -d "$destination" ]; then
      avis "$(T "« $1 » est un dossier chez toi : gardé tel quel, pas mis à jour." "\"$1\" is a folder on your side: kept as is, not updated.")"
      return 0
    fi
    if [ -f "$destination" ]; then
      if identiques "$source" "$destination"; then return 0; fi
      if ! mkdir -p "$(dirname "$SAUVEGARDE/$1")" || ! cp -p "$destination" "$SAUVEGARDE/$1"; then
        avis "$(T "Impossible de sauvegarder « $1 » : il est gardé tel quel, pas mis à jour." "Cannot back up \"$1\": it is kept as is, not updated.")"
        return 0
      fi
      SAUVES=$((SAUVES + 1))
      if cp "$source" "$destination"; then REMPLACES=$((REMPLACES + 1)); fi
    else
      mkdir -p "$(dirname "$destination")" 2>/dev/null
      if cp "$source" "$destination"; then AJOUTES=$((AJOUTES + 1)); fi
    fi
  else
    mkdir -p "$(dirname "$destination")" 2>/dev/null
    cp "$source" "$destination"
  fi
  if [ -x "$source" ]; then chmod +x "$destination" 2>/dev/null || true; fi
}

if [ "$GARDE" = "oui" ]; then
  ok "$(T "D'accord $D ce dossier devient ton dossier Bobine (installé sur place)." "OK, this folder becomes your Bobine folder (installed in place).")"
else
  if [ "$GARDE" = "maj" ]; then
    # Un dossier de sauvegarde par mise à jour, horodaté ; un suffixe le rend unique
    # si deux mises à jour tombent dans la même minute.
    HORODATAGE="$(date '+%Y%m%d-%H%M')"
    SAUVEGARDE="$CIBLE/.bobine-sauvegarde-$HORODATAGE"
    n=1
    while [ -e "$SAUVEGARDE" ] || [ -L "$SAUVEGARDE" ]; do
      n=$((n + 1)); SAUVEGARDE="$CIBLE/.bobine-sauvegarde-$HORODATAGE-$n"
    done
    # Le nom du vault : si tu as gardé la proposition, on reprend celui de ta configuration.
    ANCIEN_NOM="$(grep -m1 '^NOM=' "$CIBLE/config.env" 2>/dev/null | cut -d'=' -f2- | tr -d '"' || true)"
    if [ -n "${ANCIEN_NOM:-}" ] && [ "$NOM_VAULT" = "${NOM_DEFAUT:-$NOM_VAULT}" ] && [ "$ANCIEN_NOM" != "$NOM_VAULT" ]; then
      NOM_VAULT="$ANCIEN_NOM"
      ok "$(T "Nom repris de ta configuration : $NOM_VAULT" "Name taken from your configuration: $NOM_VAULT")"
    fi
  fi
  for f in ingest.py filtre.py enrichir.py generate_page.py graphe.py \
           watch-linux.sh inbox_server.py page_server.py demander.py activer-page-web.sh install-linux.sh desinstaller-linux.sh \
           page-locale.sh activer-demander.sh desactiver-demander.sh ouvrir-ma-page.sh \
           statut.py statut.sh requirements.txt config.example.env filtres.exemple.yaml \
           LICENSE; do
    installer_fichier "$f"
  done
  for dossier in exemples systemd; do
    [ -d "$DEPOT/$dossier" ] || continue
    while IFS= read -r chemin; do
      installer_fichier "${chemin#"$DEPOT"/}"
    done < <(find "$DEPOT/$dossier" -type f 2>/dev/null)
  done
  # README.md et .gitignore : fournis à l'installation ; déjà présents, ils sont à toi, on n'y touche pas.
  for f in README.md .gitignore; do
    if [ -f "$DEPOT/$f" ] && [ ! -e "$CIBLE/$f" ] && [ ! -L "$CIBLE/$f" ]; then
      cp "$DEPOT/$f" "$CIBLE/$f"
    fi
  done
  if [ "$GARDE" = "maj" ]; then
    if [ "$REMPLACES" -eq 0 ] && [ "$AJOUTES" -eq 0 ]; then
      ok "$(T "Ton dossier Bobine est déjà à jour : $(affiche "$CIBLE")" "Your Bobine folder is already up to date: $(affiche "$CIBLE")")"
    else
      BILAN=""
      if [ "$REMPLACES" -eq 1 ]; then BILAN="$(T "1 fichier remplacé" "1 file replaced")"; fi
      if [ "$REMPLACES" -gt 1 ]; then BILAN="$(T "$REMPLACES fichiers remplacés" "$REMPLACES files replaced")"; fi
      if [ "$AJOUTES" -eq 1 ]; then BILAN="${BILAN:+$BILAN, }$(T "1 fichier ajouté" "1 file added")"; fi
      if [ "$AJOUTES" -gt 1 ]; then BILAN="${BILAN:+$BILAN, }$(T "$AJOUTES fichiers ajoutés" "$AJOUTES files added")"; fi
      if [ "$SAUVES" -gt 0 ]; then
        BILAN="$BILAN, $(T "anciens fichiers gardés dans ${SAUVEGARDE##*/}/" "previous files kept in ${SAUVEGARDE##*/}/")"
      fi
      ok "$(T "Mise à jour de ton dossier Bobine : $BILAN" "Your Bobine folder is updated: $BILAN")"
    fi
    note "$(T "Tes fiches, tes réglages et tes pages n'ont pas bougé." "Your notes, settings and pages were not touched.")"
  else
    ok "$(T "Fichiers installés dans : $(affiche "$CIBLE")" "Files installed in: $(affiche "$CIBLE")")"
  fi
fi
cd "$CIBLE" || exit 1
SCRIPT_DIR="$(pwd)"

# ------------------------------------------------- petits plus (dossier propre)
mkdir -p logs
[ -f inbox.txt ] || touch inbox.txt
chmod +x watch-linux.sh inbox_server.py page_server.py activer-page-web.sh desinstaller-linux.sh \
  activer-demander.sh desactiver-demander.sh ouvrir-ma-page.sh statut.sh 2>/dev/null || true

# Une petite page d'accueil (elle sera remplacée toute seule au premier vrai passage).
if [ ! -f "vault.html" ] && [ "${LANGUE_INTERFACE:-en}" != fr ]; then
  cat > "vault.html" <<'PAGE'
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Bobine</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
       background:#201a3d;color:#f3ecff;font-family:-apple-system,"SF Pro Text",Helvetica,sans-serif}
  .carte{background:#2c2452;border:1px solid #4a3f7d;border-radius:18px;padding:40px 46px;
         max-width:540px;text-align:center;box-shadow:0 18px 60px rgba(0,0,0,.35)}
  h1{margin:0 0 12px;font-size:26px}
  p{margin:8px 0;color:#c9bdf0;line-height:1.55}
  .petit{font-size:13px;color:#8f83bd;margin-top:18px}
</style>
</head>
<body>
  <div class="carte">
    <h1>🎞️ Bobine</h1>
    <p>Your page is ready. It will fill up automatically<br>after your first shared video.</p>
    <p class="petit">This page lives on your machine.<br>(Drop a link in inbox.txt, or let the schedule run.)</p>
  </div>
</body>
</html>
PAGE
fi
if [ ! -f "vault.html" ]; then
  cat > "vault.html" <<'PAGE'
<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Bobine</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
       background:#201a3d;color:#f3ecff;font-family:system-ui,Helvetica,sans-serif}
  .carte{background:#2c2452;border:1px solid #4a3f7d;border-radius:18px;padding:40px 46px;
         max-width:540px;text-align:center;box-shadow:0 18px 60px rgba(0,0,0,.35)}
  h1{margin:0 0 12px;font-size:26px}
  p{margin:8px 0;color:#c9bdf0;line-height:1.55}
  .petit{font-size:13px;color:#8f83bd;margin-top:18px}
</style>
</head>
<body>
  <div class="carte">
    <h1>🎞️ Bobine</h1>
    <p>Ta page est prête — elle se remplira automatiquement<br>après ta première vidéo partagée.</p>
    <p class="petit">Cette page vit sur ta machine.<br>(Dépose un lien dans inbox.txt, ou laisse tourner le réveil.)</p>
  </div>
</body>
</html>
PAGE
fi

# ---------------------------------------------------------------- 4. clé API
etape "$(T "4/7 $D Les résumés automatiques (clé API)" "4/7 - Automatic summaries (API key)")"
note "$(T "Facultatif mais recommandé : un résumé + des thèmes pour chaque vidéo." "Optional but recommended: a summary + topics for each video.")"
note "$(T "C'est TA clé (quelques centimes pour des centaines de vidéos) ; elle reste ici, sur ta machine." "It is YOUR key (a few cents for hundreds of videos); it stays here, on your machine.")"
API_BLOC=""
ANCIENNE_CONFIG=""
if [ -f config.env ]; then
  ANCIENNE_CONFIG="config.env.bak-$(date '+%Y%m%d-%H%M%S')"
  cp config.env "$ANCIENNE_CONFIG"
  chmod 600 "$ANCIENNE_CONFIG"   # elle contient la clé API : lisible par toi seul
  note "$(T "Ancienne configuration sauvegardée dans $ANCIENNE_CONFIG" "Previous configuration backed up to $ANCIENNE_CONFIG")"
fi
VIEILLE_CLE=""
if [ -n "$ANCIENNE_CONFIG" ]; then
  VIEILLE_CLE="$(grep -m1 -E '^(DEEPSEEK|OPENAI|OPENROUTER|GEMINI)_API_KEY=|^API_KEY=' "$ANCIENNE_CONFIG" 2>/dev/null || true)"
fi
if [ -n "$VIEILLE_CLE" ]; then
  if confirmer "$(T "Une clé API était déjà configurée $D la garder ?" "An API key was already configured. Keep it?")" "o"; then
    API_BLOC="$VIEILLE_CLE"
    VIEUX_MODELE="$(grep -m1 -E '^API_MODEL=' "$ANCIENNE_CONFIG" 2>/dev/null || true)"
    [ -n "$VIEUX_MODELE" ] && API_BLOC="$API_BLOC
$VIEUX_MODELE"
    ok "$(T "Clé conservée" "Key kept")"
  else
    VIEILLE_CLE=""
  fi
fi
if [ -z "$API_BLOC" ] && confirmer "$(T "Activer les résumés automatiques ?" "Turn on automatic summaries?")" "o"; then
  echo "$(T "   1) DeepSeek    $D le moins cher (recommandé)" "   1) DeepSeek    - cheapest (recommended)")"
  echo "   2) OpenAI"
  echo "$(T "   3) OpenRouter  $D des modèles gratuits existent" "   3) OpenRouter  - free models exist")"
  echo "$(T "   4) Un autre service compatible OpenAI" "   4) Another OpenAI-compatible service")"
  echo "$(T "   5) Plus tard" "   5) Later")"
  CHOIX="$(question "$(T "Ton choix" "Your choice")" "1")"
  case "$CHOIX" in
    1)
      CLE="$(secret "$(T "Colle ta clé DeepSeek (platform.deepseek.com)" "Paste your DeepSeek key (platform.deepseek.com)")")"
      CLE="$(printf '%s' "$CLE" | tr -d '[:space:]')"
      if [ -n "$CLE" ]; then API_BLOC="DEEPSEEK_API_KEY=$CLE"; ok "$(T "Clé DeepSeek enregistrée (masquée)" "DeepSeek key saved (hidden)")"; fi ;;
    2)
      CLE="$(secret "$(T "Colle ta clé OpenAI (platform.openai.com/api-keys)" "Paste your OpenAI key (platform.openai.com/api-keys)")")"
      CLE="$(printf '%s' "$CLE" | tr -d '[:space:]')"
      if [ -n "$CLE" ]; then
        API_BLOC="OPENAI_API_KEY=$CLE
API_MODEL=gpt-4o-mini"
        ok "$(T "Clé OpenAI enregistrée (masquée)" "OpenAI key saved (hidden)")"
      fi ;;
    3)
      CLE="$(secret "$(T "Colle ta clé OpenRouter (openrouter.ai)" "Paste your OpenRouter key (openrouter.ai)")")"
      CLE="$(printf '%s' "$CLE" | tr -d '[:space:]')"
      if [ -n "$CLE" ]; then
        MODELE="$(question "$(T "Identifiant du modèle (bouton « copier » sur la page du modèle)" "Model identifier (the \"copy\" button on the model's page)")" "")"
        API_BLOC="OPENROUTER_API_KEY=$CLE"
        [ -n "$MODELE" ] && API_BLOC="$API_BLOC
API_MODEL=$MODELE"
        ok "$(T "Clé OpenRouter enregistrée (masquée)" "OpenRouter key saved (hidden)")"
      fi ;;
    4)
      CLE="$(secret "$(T "Colle ta clé API" "Paste your API key")")"
      CLE="$(printf '%s' "$CLE" | tr -d '[:space:]')"
      BASE="$(question "$(T "Adresse (base_url) du service, ex. https://api.exemple.com/v1" "Service address (base_url), e.g. https://api.example.com/v1")" "")"
      MODELE="$(question "$(T "Identifiant du modèle" "Model identifier")" "")"
      if [ -n "$CLE" ] && [ -n "$BASE" ]; then
        API_BLOC="API_KEY=$CLE
API_BASE_URL=$BASE"
        [ -n "$MODELE" ] && API_BLOC="$API_BLOC
API_MODEL=$MODELE"
        ok "$(T "Clé enregistrée (masquée)" "Key saved (hidden)")"
      fi ;;
    *)
      note "$(T "D'accord $D tu pourras ajouter ta clé plus tard dans config.env." "OK, you can add your key later in config.env.")" ;;
  esac
  if [ -z "$API_BLOC" ]; then
    note "$(T "(pas de clé pour l'instant : tu pourras en ajouter une plus tard dans config.env)" "(no key for now: you can add one later in config.env)")"
  fi
fi

# ---------------------------------------------------------------- 5. options
etape "$(T "5/7 $D Les options" "5/7 - Options")"
REVEIL="non"; CARTE="oui"
if confirmer "$(T "Installer le réveil automatique (systemd : toutes les 15 minutes, et dès qu'un lien arrive) ?" "Install the automatic schedule (systemd: every 15 minutes, and as soon as a link arrives)?")" "o"; then
  REVEIL="oui"
fi
if confirmer "$(T "Générer aussi la carte des thèmes (graph.html) ?" "Also generate the topics map (graph.html)?")" "o"; then
  CARTE="oui"; else CARTE="non"
fi

# Profil (facultatif) : quelques lignes sur toi pour le bloc « Pour toi ».
# Jamais écrasé : s'il existe déjà, on le garde tel quel.
if [ ! -f "Mon profil.txt" ]; then
  note "$(T "Bobine peut te dire ce que chaque vidéo t'apporte. Pour ça, décris-toi en une ou deux phrases." "Bobine can tell you what each video brings you. To do that, describe yourself in a sentence or two.")"
  note "$(T "(facultatif : appuie sur Entrée pour passer ; tu pourras le faire plus tard dans « Mon profil.txt »)" "(optional: press Enter to skip; you can do it later in \"Mon profil.txt\")")"
  PROFIL="$(question "$(T "Qui es-tu, et que cherches-tu dans tes vidéos ?" "Who are you, and what are you looking for in your videos?")" "")"
  {
    echo "$(T "# Ton profil Bobine (facultatif)." "# Your Bobine profile (optional).")"
    echo "$(T "# Écris quelques lignes sur toi : ce que tu fais, ce que tu cherches dans tes vidéos." "# Write a few lines about yourself: what you do, what you look for in your videos.")"
    echo "$(T "# Bobine s'en sert pour le bloc « Pour toi » de chaque fiche." "# Bobine uses it for the \"For you\" block of each note.")"
    echo "$(T "# Les lignes qui commencent par # sont des explications : elles ne sont jamais lues." "# Lines starting with # are explanations: they are never read.")"
    echo "$(T "# Ce texte est envoyé à ton service d'IA avec les demandes de résumé : évite les informations sensibles." "# This text is sent to your AI service with the summary requests: avoid sensitive information.")"
    echo
    if [ -n "$PROFIL" ]; then printf '%s\n' "$PROFIL"; fi
  } > "Mon profil.txt"
  chmod 600 "Mon profil.txt"
  if [ -n "$PROFIL" ]; then ok "$(T "Profil enregistré (Mon profil.txt)" "Profile saved (Mon profil.txt)")"; else note "$(T "Pas de profil pour l'instant : « Mon profil.txt » t'attend." "No profile for now: \"Mon profil.txt\" is waiting for you.")"; fi
else
  ok "$(T "Profil conservé (Mon profil.txt)" "Profile kept (Mon profil.txt)")"
fi

# écrire config.env (nouveau, en gardant l'éventuelle clé récupérée)
{
  echo "$(T "# Bobine $D configuration (généré par install-linux.sh le $(date '+%d/%m/%Y'))" "# Bobine configuration (generated by install-linux.sh on $(date '+%Y-%m-%d'))")"
  echo "$(T "# Détails et réglages avancés : voir config.example.env" "# Details and advanced settings: see config.example.env")"
  echo
  echo "NOM=\"$NOM_VAULT\""
  echo "CARTE=\"$CARTE\""
  echo "LANGUE_INTERFACE=${LANGUE_INTERFACE:-en}"
  if [ -n "$API_BLOC" ]; then
    echo
    echo "$API_BLOC"
    case "$API_BLOC" in
      *API_MODEL=*) ;;
      *DEEPSEEK_API_KEY=*)
        echo "$(T "# Modèle des résumés (facultatif) : deepseek-chat par défaut. Si DeepSeek" "# Summary model (optional): deepseek-chat by default. If DeepSeek")"
        echo "$(T "# le retire, mets ici l'identifiant actuel (voir platform.deepseek.com) :" "# removes it, put the current identifier here (see platform.deepseek.com):")"
        echo "#API_MODEL=deepseek-chat" ;;
    esac
  fi
  echo
  echo "$(T "# Langue des résumés : fr (défaut) ou en" "# Summary language: fr (default) or en")"
  echo "#LANGUE_RESUMES=en"
  # Réglages avancés de l'ancienne configuration, gardés tels quels (chemins,
  # cookies, notification, jeton du serveur de liens, mot de passe de la page…).
  if [ -n "$ANCIENNE_CONFIG" ]; then
    GARDES="$(grep -E '^(VAULT|INBOX|FFMPEG_DIR|COOKIES|LANGUE_RESUMES|NOTIF_CMD|INBOX_TOKEN|PAGE_PASSWORD|PAGE_ORIGIN|DEMANDER)=' "$ANCIENNE_CONFIG" 2>/dev/null || true)"
    if [ -n "$GARDES" ]; then
      echo
      echo "$(T "# Réglages repris de ta configuration précédente :" "# Settings kept from your previous configuration:")"
      echo "$GARDES"
    fi
  fi
} > config.env
chmod 600 config.env
# Jeton de l'extension Chromium et du serveur de liens : créé s'il manque, jamais remplacé.
if ! grep -Eq '^INBOX_TOKEN=["'"'"']?[^"'"'"'[:space:]]' config.env; then
  JETON_NOUVEAU="$("$PY" -c 'import secrets; print(secrets.token_hex(16))')"
  if [ -n "$JETON_NOUVEAU" ]; then
    sed -i '/^INBOX_TOKEN=["'"'"']*[[:space:]]*$/d' config.env   # ligne vide laissée par une ancienne config
    { echo; echo "$(T "# Jeton de l'extension Chromium (ligne de couplage : ./activer-page-web.sh ton-domaine)" "# Chromium extension token (pairing line: ./activer-page-web.sh your-domain)")"; echo "INBOX_TOKEN=\"$JETON_NOUVEAU\""; } >> config.env
  fi
  unset JETON_NOUVEAU
fi
ok "$(T "config.env écrit (clé comprise, lisible par toi seul)" "config.env written (key included, readable by you only)")"

# ---------------------------------------------------------------- 6. dépendances
etape "$(T "6/7 $D Environnement Python et dépendances" "6/7 - Python environment and dependencies")"
mkdir -p logs
if [ ! -d .venv ]; then
  note "$(T "Création de l'environnement Python…" "Creating the Python environment…")"
  "$PY" -m venv .venv || { avis "$(T "Impossible de créer l'environnement." "Cannot create the environment.")"; note "$(T "Souvent, il manque :  sudo apt install python3-venv" "Often, this is missing:  sudo apt install python3-venv")"; exit 1; }
fi
if [ -x .venv/bin/python ]; then
  # En arrière-plan, pour afficher l'attente ; méthode et détails : logs/install.log.
  ( installer_dependances ) > logs/install.log 2>&1 &
  pid=$!
  tours=0
  while kill -0 "$pid" 2>/dev/null; do
    case $((tours % 4)) in
      0) points="." ;; 1) points=".." ;; 2) points="..." ;; 3) points="...." ;;
    esac
    printf "\r  ${FONCE}⏳ %s%-4s  (%s)${FIN}" "$(T "Installation des dépendances" "Installing dependencies")" "$points" "$(T "1 à 3 minutes" "1 to 3 minutes")"
    tours=$((tours + 1))
    sleep 1
  done
  wait "$pid"
  rc=$?
  printf "\r%*s\r" 70 ""
  if [ "$rc" -ne 0 ]; then
    avis "$(T "L'installation des dépendances a échoué $D détails dans logs/install.log" "Installing the dependencies failed. Details in logs/install.log")"
    exit 1
  fi
  ok "$(T "Dépendances installées (yt-dlp, faster-whisper, gallery-dl, numpy)" "Dependencies installed (yt-dlp, faster-whisper, gallery-dl, numpy)")"
else
  avis "$(T "L'environnement .venv est introuvable." "The .venv environment cannot be found.")"
  exit 1
fi

if command -v ffmpeg >/dev/null 2>&1; then
  ok "$(T "ffmpeg trouvé" "ffmpeg found")"
else
  avis "$(T "ffmpeg est introuvable $D nécessaire pour la transcription." "ffmpeg is missing, needed for transcription.")"
  if confirmer "$(T "L'installer maintenant avec apt ? (sudo apt install ffmpeg)" "Install it now with apt? (sudo apt install ffmpeg)")" "o"; then
    # shellcheck disable=SC2024  # le journal appartient à l'utilisateur, c'est voulu
    if sudo apt-get install -y ffmpeg > logs/ffmpeg-install.log 2>&1; then
      ok "$(T "ffmpeg installé" "ffmpeg installed")"
    else
      avis "$(T "L'installation de ffmpeg a échoué $D détails dans logs/ffmpeg-install.log" "Installing ffmpeg failed. Details in logs/ffmpeg-install.log")"
      note "$(T "Installe-le à la main :   sudo apt install ffmpeg" "Install it by hand:   sudo apt install ffmpeg")"
    fi
  else
    note "$(T "D'accord $D plus tard :   sudo apt install ffmpeg" "OK, later:   sudo apt install ffmpeg")"
  fi
fi

# ---------------------------------------------------------------- génération locale
PAGE_PRETE="non"
if preparer_page; then
  PAGE_PRETE="oui"
else
  note "$(T "La page précédente reste disponible si elle existe." "The previous page stays available if there is one.")"
fi

# ---------------------------------------------------------------- 7. réveil + finitions
etape "$(T "7/7 $D Le réveil automatique (systemd) et les finitions" "7/7 - The automatic schedule (systemd) and finishing touches")"
# Bobine n'en fait tourner qu'un à la fois : celui d'un autre dossier n'est
# remplacé qu'avec ton accord (reveil_libre). Les anciennes unités d'un autre nom
# qui relèvent CE dossier sont proposées au remplacement (ranger_anciens_reveils).
UNIT_DIR="$HOME/.config/systemd/user"
if [ "$REVEIL" = "oui" ] && ! reveil_libre "$UNIT_DIR/bobine-watch.service" "$SCRIPT_DIR/watch-linux.sh"; then
  REVEIL="non"
elif [ "$REVEIL" = "oui" ]; then
  ranger_anciens_reveils "$UNIT_DIR" "$SCRIPT_DIR/watch-linux.sh" \
    bobine-watch.service bobine-page.service bobine-inbox.service bobine-tunnel.service
  mkdir -p "$UNIT_DIR"
  # Un lien symbolique est remplacé par un vrai fichier : sa cible n'est jamais réécrite.
  for unite in bobine-watch.service bobine-watch.timer bobine-watch.path; do
    if [ -L "$UNIT_DIR/$unite" ]; then rm -f "$UNIT_DIR/$unite"; fi
  done
  # Les chemins sont cités entre guillemets : un dossier avec des espaces reste
  # lisible pour systemd, et la lecture des réveils sait reconnaître un chemin cité.
  cat > "$UNIT_DIR/bobine-watch.service" <<EOF
[Unit]
Description=$(T "Bobine $D relève la boîte de réception et prépare les fiches" "Bobine: checks the inbox and prepares the notes")

[Service]
Type=oneshot
ExecStart=/bin/bash "$SCRIPT_DIR/watch-linux.sh"
WorkingDirectory="$SCRIPT_DIR"
EOF
  cat > "$UNIT_DIR/bobine-watch.timer" <<EOF
[Unit]
Description=$(T "Bobine $D réveil toutes les 15 minutes" "Bobine: wake-up every 15 minutes")

[Timer]
OnCalendar=*:0/15
Persistent=true

[Install]
WantedBy=timers.target
EOF
  cat > "$UNIT_DIR/bobine-watch.path" <<EOF
[Unit]
Description=$(T "Bobine $D déclenche la relève dès qu'un lien arrive" "Bobine: triggers the check as soon as a link arrives")

[Path]
PathModified="$SCRIPT_DIR/inbox.txt"
Unit=bobine-watch.service

[Install]
WantedBy=paths.target
EOF
  if systemctl --user daemon-reload 2>/dev/null && systemctl --user enable --now bobine-watch.timer 2>/dev/null; then
    ok "$(T "Réveil installé (minuteur systemd) $D premier passage imminent" "Scheduled job installed (systemd timer), first run imminent")"
    if systemctl --user enable --now bobine-watch.path 2>/dev/null; then
      ok "$(T "Relève instantanée activée $D un lien poussé part tout de suite" "Instant check turned on: a pushed link is processed right away")"
    else
      avis "$(T "Relève instantanée indisponible ici $D le minuteur reste (15 minutes)." "Instant check unavailable here: the timer stays (15 minutes).")"
    fi
    linger="$(loginctl show-user "$USER" -p Linger 2>/dev/null | cut -d= -f2 || true)"
    if [ "${linger:-}" != "yes" ]; then
      if loginctl enable-linger "$USER" 2>/dev/null; then
        ok "$(T "Le réveil tournera même sans session ouverte (linger activé)" "The schedule will run even without an open session (linger enabled)")"
      else
        avis "$(T "Le réveil ne tourne que pendant tes sessions ouvertes." "The schedule only runs during your open sessions.")"
        note "$(T "Pour qu'il tourne en permanence :   sudo loginctl enable-linger $USER" "To make it run permanently:   sudo loginctl enable-linger $USER")"
      fi
    fi
  else
    avis "$(T "systemd --user n'est pas disponible ici $D le réveil n'a pas été activé." "systemd --user is not available here: the schedule was not turned on.")"
    note "$(T "Ajoute plutôt cette ligne à ta crontab (crontab -e) :" "Add this line to your crontab instead (crontab -e):")"
    note "*/15 * * * * /bin/bash $SCRIPT_DIR/watch-linux.sh >/dev/null 2>&1"
    REVEIL="cron"
  fi
else
  note "$(T "D'accord $D pas de réveil. Tu pourras lancer ./watch-linux.sh à la main." "OK, no schedule. You can run ./watch-linux.sh by hand.")"
fi

# Bonus : Crush (lecture des fiches dans le terminal)
if command -v crush >/dev/null 2>&1; then
  ok "$(T "Crush est déjà installé ✓ (lance « crush » dans ce dossier pour interroger tes fiches)" "Crush is already installed ✓ (run \"crush\" in this folder to query your notes)")"
else
  note "$(T "Bonus (facultatif) : Crush, un assistant IA pour le terminal $D il lit tes" "Bonus (optional): Crush, an AI assistant for the terminal. It reads your")"
  note "$(T "fiches quand tu le lances ici. Installation : voir README.md, « Crush »." "notes when you launch it here. Installation: see README.md, \"Crush\".")"
fi

# On prépare .crushrc : lu automatiquement quand on lance « crush » dans ce dossier.
if [ -f .crushrc ]; then
  cp .crushrc ".crushrc.bak-$(date '+%Y%m%d-%H%M%S')" 2>/dev/null && note "$(T "Ancien .crushrc sauvegardé (.crushrc.bak-…)" "Previous .crushrc backed up (.crushrc.bak-…)")"
fi
{
  echo "$(T "# Bobine $D réglages de Crush pour ce dossier (lus automatiquement par « crush »)." "# Bobine: Crush settings for this folder (read automatically by \"crush\").")"
  case "${API_BLOC:-}" in
    *DEEPSEEK_API_KEY=*)
      CLE_CRUSH="$(printf '%s\n' "$API_BLOC" | grep -m1 '^DEEPSEEK_API_KEY=' | cut -d= -f2-)"
      echo "$(T "# Ta clé (la même que pour tes résumés $D aussi dans config.env) :" "# Your key (the same as for your summaries, also in config.env):")"
      echo "export DEEPSEEK_API_KEY=\"$CLE_CRUSH\""
      echo
      echo "$(T "# Le fournisseur et le modèle (rapide et économique) :" "# The provider and the model (fast and cheap):")"
      echo 'provider add deepseek --type openai-compat --base-url "https://api.deepseek.com/v1" --api-key "$DEEPSEEK_API_KEY"'
      echo "model large deepseek/deepseek-v4-flash"
      echo "model small deepseek/deepseek-v4-flash"
      ;;
    *OPENAI_API_KEY=*)
      CLE_CRUSH="$(printf '%s\n' "$API_BLOC" | grep -m1 '^OPENAI_API_KEY=' | cut -d= -f2-)"
      echo "$(T "# Ta clé (la même que pour tes résumés $D aussi dans config.env) :" "# Your key (the same as for your summaries, also in config.env):")"
      echo "export OPENAI_API_KEY=\"$CLE_CRUSH\""
      echo
      echo "$(T "# Le fournisseur :" "# The provider:")"
      echo 'provider add openai --type openai --base-url "https://api.openai.com/v1" --api-key "$OPENAI_API_KEY"'
      ;;
    *OPENROUTER_API_KEY=*)
      CLE_CRUSH="$(printf '%s\n' "$API_BLOC" | grep -m1 '^OPENROUTER_API_KEY=' | cut -d= -f2-)"
      echo "$(T "# Ta clé (la même que pour tes résumés $D aussi dans config.env) :" "# Your key (the same as for your summaries, also in config.env):")"
      echo "export OPENROUTER_API_KEY=\"$CLE_CRUSH\""
      echo
      echo "$(T "# Le fournisseur :" "# The provider:")"
      echo 'provider add openrouter --type openrouter --base-url "https://openrouter.ai/api/v1" --api-key "$OPENROUTER_API_KEY"'
      ;;
    *)
      echo "$(T "# Pas de clé API pour l'instant $D la même clé que tes résumés ira ici." "# No API key for now: the same key as your summaries will go here.")"
      echo "$(T "# Quand tu l'auras, décommente ces lignes :" "# When you have it, uncomment these lines:")"
      echo '# export DEEPSEEK_API_KEY="sk-…"'
      echo '# provider add deepseek --type openai-compat --base-url "https://api.deepseek.com/v1" --api-key "$DEEPSEEK_API_KEY"'
      echo "# model large deepseek/deepseek-v4-flash"
      echo "# model small deepseek/deepseek-v4-flash"
      ;;
  esac
  echo
  echo "$(T "# Lecture seule : Crush lit et cherche tes fiches (sans te demander à chaque fois)." "# Read-only: Crush reads and searches your notes (without asking you each time).")"
  echo "$(T "# Les outils qui modifient des fichiers, lancent des commandes ou vont sur internet" "# The tools that modify files, run commands or go on the internet")"
  echo "$(T "# sont retirés : Crush ne peut ni écrire, ni exécuter, ni envoyer tes fiches ailleurs." "# are removed: Crush can neither write, nor run, nor send your notes elsewhere.")"
  echo "permissions allow view ls grep glob"
  echo "permissions deny bash edit multiedit write fetch download sourcegraph lsp_rename lsp_replace_symbol"
  echo
  echo "$(T "# Pas de statistiques anonymes." "# No anonymous statistics.")"
  echo "option metrics false"
} > .crushrc
chmod 600 .crushrc
if [ -n "${CLE_CRUSH:-}" ]; then
  ok "$(T "Crush pré-réglé (.crushrc $D il prendra ta clé tout seul)" "Crush preset (.crushrc: it will pick up your key by itself)")"
else
  note "$(T "Crush pré-réglé (.crushrc $D il te manquera juste une clé API, une ligne t'y attend)" "Crush preset (.crushrc: only an API key is missing, a line is waiting for it)")"
fi

# ---------------------------------------------------------------- 8. Demander
# Dernière question : rien n'est imposé. Le défaut reprend l'ancien choix.
etape "$(T "Pour finir : Demander" "Last: Demander")"
note "$(T "Demander : pose des questions à l'IA sur tes vidéos et modifie ton profil, depuis ta page." "Demander: ask the AI questions about your videos and edit your profile, from your page.")"
note "$(T "Tu pourras changer d'avis à tout moment :  ./activer-demander.sh  ou  ./desactiver-demander.sh" "You can change your mind at any time:  ./activer-demander.sh  or  ./desactiver-demander.sh")"
DEFAUT_DEMANDER="o"
DEMANDER_ACTIF="non"
if [ "$(lire_demander)" = non ]; then DEFAUT_DEMANDER="n"; fi
if confirmer "$(T "Activer Demander (poser des questions à l'IA depuis ta page) ?" "Turn on Demander (ask the AI questions from your page)?")" "$DEFAUT_DEMANDER"; then
  if [ "${PAGE_PRETE:-non}" = oui ]; then activer_demander page-prete; else activer_demander; fi
  rc_demander=$?
  annoncer_activation "$rc_demander"
  if [ "$rc_demander" -eq 0 ]; then DEMANDER_ACTIF="oui"; fi
  case "$rc_demander" in
    0) DEMANDER_ETAT="$(T "oui (pour l'adresse :  ./ouvrir-ma-page.sh)" "yes (for the address:  ./ouvrir-ma-page.sh)")" ;;
    1) DEMANDER_ETAT="$(T "oui (ta page n'a pas démarré : relance  ./activer-demander.sh)" "yes (your page did not start: run  ./activer-demander.sh  again)")" ;;
    *) DEMANDER_ETAT="non modifié (config.env n'a pas pu être mis à jour)" ;;
  esac
else
  desactiver_demander
  rc_demander=$?
  if [ "$rc_demander" -eq 2 ]; then
    DEMANDER_ETAT="$(T "non modifié (config.env n'a pas pu être mis à jour)" "unchanged (config.env could not be updated)")"
  else
    DEMANDER_ETAT="$(T "non" "no")"
    ok "$(T "D'accord : Demander n'est pas activé. Ta page reste lisible (vault.html)." "OK: Demander is not turned on. Your page stays readable (vault.html).")"
    note "$(T "Pour l'activer plus tard :  ./activer-demander.sh  (dans ton dossier Bobine)" "To turn it on later:  ./activer-demander.sh  (in your Bobine folder)")"
  fi
fi

# ---------------------------------------------------------------- résumé final
echo
printf "${VERT}${GRAS}  ✨ %s${FIN}\n\n" "$(T "C'est prêt !" "All set!")"
printf "%s\n" "$(T "   Dossier         : $SCRIPT_DIR" "   Folder          : $SCRIPT_DIR")"
printf "%s\n" "$(T "   Nom du vault    : $NOM_VAULT" "   Vault name      : $NOM_VAULT")"
if [ -n "$API_BLOC" ]; then
  printf "%s\n" "$(T "   Résumés auto    : oui" "   Auto summaries  : yes")"
else
  printf "%s\n" "$(T "   Résumés auto    : non (ajoute une clé dans config.env quand tu veux)" "   Auto summaries  : no (add a key in config.env whenever you like)")"
fi
printf "%s\n" "$(T "   Réveil 15 min   : $(oui_non "$REVEIL")" "   15-min schedule : $(oui_non "$REVEIL")")"
printf "%s\n" "$(T "   Carte (graphe)  : $(oui_non "$CARTE")" "   Map (graph)     : $(oui_non "$CARTE")")"
printf "%s\n" "$(T "   Boîte à liens   : $SCRIPT_DIR/inbox.txt" "   Link inbox      : $SCRIPT_DIR/inbox.txt")"
printf "%s\n" "$(T "   Demander        : $DEMANDER_ETAT" "   Demander        : $DEMANDER_ETAT")"
echo
printf "   ${GRAS}%s${FIN}\n" "$(T "Et maintenant ?" "Now what?")"
printf "%s\n" "$(T "   1. Dépose un lien dans la boîte :" "   1. Drop a link in the inbox:")"
printf "        echo 'https://youtu.be/jNQXAC9IVRw' >> %s/inbox.txt\n" "$SCRIPT_DIR"
printf "%s\n" "$(T "   2. Déclenche un passage tout de suite :" "   2. Trigger a run right away:")"
printf "        systemctl --user start bobine-watch.service\n"
printf "%s\n" "$(T "   3. Surveille :  tail -f $SCRIPT_DIR/logs/watch.log" "   3. Watch:  tail -f $SCRIPT_DIR/logs/watch.log")"
if [ "${DEMANDER_ACTIF:-non}" = oui ]; then
  printf "%s\n" "$(T "   4. Ta page, avec Demander :  ./ouvrir-ma-page.sh  (adresse et mot de passe)" "   4. Your page, with Demander:  ./ouvrir-ma-page.sh  (address and password)")"
else
  printf "%s\n" "$(T "   4. Ta page : ${VAULT_EFFECTIF:-$SCRIPT_DIR}/vault.html  (et graph.html)" "   4. Your page: ${VAULT_EFFECTIF:-$SCRIPT_DIR}/vault.html  (and graph.html)")"
fi
printf "%s\n" "$(T "   5. (Option) Les liens par HTTP : voir README.md, « Le serveur de liens »." "   5. (Option) Links over HTTP: see README.md, \"Le serveur de liens\".")"
printf "%s\n" "$(T "      Extension Chromium : ./activer-page-web.sh ton-domaine.tld affiche la ligne à coller." "      Chromium extension: ./activer-page-web.sh your-domain.tld prints the line to paste.")"
printf "%s\n" "$(T "   6. Un jour, pour arrêter Bobine sans supprimer tes fichiers :  ./desinstaller-linux.sh" "   6. One day, to stop Bobine without deleting your files:  ./desinstaller-linux.sh")"
if [ -z "$GARDE" ] || [ "$GARDE" = "maj" ]; then
  echo
  printf "   ${GRAS}%s${FIN}\n" "$(T "Un dernier réflexe $D le ménage :" "One last habit: tidying up:")"
  printf "%s\n" "$(T "   • ton vault vit ici :       $(affiche "$CIBLE")" "   • your vault lives here:    $(affiche "$CIBLE")")"
  printf "%s\n" "$(T "   • le dossier téléchargé :   $(affiche "$DEPOT")" "   • the downloaded folder:    $(affiche "$DEPOT")")"
  printf "%s\n" "$(T "     ne sert plus à rien $D tu peux le supprimer." "     is no longer needed: you can delete it.")"
fi

# ---------------------------------------------------------- générique de fin
echo
if [ -t 1 ]; then
  DELAI="0.09"
  MISE="$(T "Mise en bobine…" "Winding the reel…")"
  printf "   ${FONCE}🎞️  %s${FIN}" "$MISE"
  for c in ⣾ ⣽ ⣻ ⢿ ⡿ ⣟ ⣯ ⣷ ⣾ ⣽; do
    printf "\r   ${FONCE}🎞️  %s${FIN} ${VIOLET}${c}${FIN}" "$MISE"
    sleep 0.07
  done
  printf "\r%*s\r" 40 ""
else
  DELAI="0"
fi
TIRET="$(printf '─%.0s' $(seq 1 45))"
VIDE45="$(printf ' %.0s' $(seq 1 45))"
PAD17="$(printf ' %.0s' $(seq 1 17))"
PAD9="$(printf ' %.0s' $(seq 1 9))"
PAD3="   "
printf "   ${FONCE}╭${TIRET}╮${FIN}\n"; sleep "$DELAI"
printf "   ${FONCE}│${VIDE45}│${FIN}\n"; sleep "$DELAI"
printf "   ${FONCE}│${FIN}${PAD17}${VIOLET}${GRAS}B O B I N E${FIN}${FONCE}${PAD17}│${FIN}\n"; sleep "$DELAI"
printf "   ${FONCE}│${VIDE45}│${FIN}\n"; sleep "$DELAI"
if [ "${LANGUE_INTERFACE:-en}" = fr ]; then
printf "   ${FONCE}│${FIN}${PAD3}chaque vidéo partagée devient une fiche${PAD3}${FONCE}│${FIN}\n"; sleep "$DELAI"
printf "   ${FONCE}│${FIN}${PAD9}à retrouver, à questionner.${PAD9}${FONCE}│${FIN}\n"; sleep "$DELAI"
else
printf "   ${FONCE}│${FIN}%*s%s%*s${FONCE}│${FIN}\n" 6 "" "each shared video becomes a note" 7 ""; sleep "$DELAI"
printf "   ${FONCE}│${FIN}%*s%s%*s${FONCE}│${FIN}\n" 9 "" "to find again, to question." 9 ""; sleep "$DELAI"
fi
printf "   ${FONCE}╰${TIRET}╯${FIN}\n"; sleep "$DELAI"
echo
printf "   ${FONCE}🎞️  %s Wahid Rouhli · github.com/wrouhli/bobine${FIN}\n\n" "$(T "écrit et réalisé par" "written and made by")"

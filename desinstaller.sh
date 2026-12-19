#!/bin/bash
# Bobine — désinstallation guidée.
# Usage : place-toi dans le dossier de ton vault, puis :  ./desinstaller.sh
#
# Arrête le réveil automatique et propose de retirer la copie iCloud.
# Tous les fichiers locaux sont conservés, y compris les vidéos.

set -u

VAULT="$(cd "$(dirname "$0")" && pwd)"

# ----------------------------------------------------------- couleurs & aides
if [ -t 1 ]; then
  FONCE=$'\033[2m'; GRAS=$'\033[1m'; VERT=$'\033[1;32m'
  JAUNE=$'\033[1;33m'; VIOLET=$'\033[1;35m'; CYAN=$'\033[1;36m'; FIN=$'\033[0m'
else
  FONCE=""; GRAS=""; VERT=""; JAUNE=""; VIOLET=""; CYAN=""; FIN=""
fi

ok()    { printf "  ${VERT}✓${FIN} %s\n" "$1"; }
etape() { printf "\n${VIOLET}${GRAS}  ── %s${FIN}\n" "$1"; }
note()  { printf "  ${FONCE}%s${FIN}\n" "$1"; }
avis()  { printf "  ${JAUNE}⚠${FIN}  %s\n" "$1"; }

# Langue des messages : T "texte fr" "texte en" (LANGUE_INTERFACE, anglais par défaut).
# ok/note/avis ci-dessus sont déjà définis : page-locale.sh ne les remplace pas.
# shellcheck disable=SC2034  # lu par page-locale.sh (dossier de config.env)
SCRIPT_DIR="$VAULT"
if [ -f "$VAULT/page-locale.sh" ]; then
  # shellcheck source=page-locale.sh
  . "$VAULT/page-locale.sh"
else
  # Sans page-locale.sh : la variable d'environnement seule décide (config.env n'est pas lu).
  T() { if [ "${LANGUE_INTERFACE:-en}" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
fi
TIRET="$(T $'\xe2\x80\x94' "-")"   # même octets qu'avant en français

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

affiche() { printf '%s' "${1/#$HOME/~}"; }

# ------------------------------------------------------------------ accueil
printf "\n${VIOLET}${GRAS}  Bobine %s %s${FIN}\n" "$TIRET" "$(T "désinstallation" "uninstall")"
printf "  ${FONCE}%s %s${FIN}\n" "$(T "Ce dossier :" "This folder:")" "$(affiche "$VAULT")"

if [ ! -f "$VAULT/watch.sh" ] || [ ! -f "$VAULT/ingest.py" ]; then
  avis "$(T "Ce dossier n'a pas l'air d'être un dossier Bobine (watch.sh / ingest.py introuvables)." "This folder does not look like a Bobine folder (watch.sh / ingest.py not found).")"
  if ! confirmer "$(T "Continuer quand même ?" "Continue anyway?")" "n"; then
    echo "  $(T "Rien n'a été touché." "Nothing was touched.")"
    exit 1
  fi
fi

NOM="Bobine"
if [ -f "$VAULT/config.env" ]; then
  ANCIEN_NOM="$(grep -m1 '^NOM=' "$VAULT/config.env" 2>/dev/null | cut -d'=' -f2- | tr -d '"' || true)"
  if [ -n "${ANCIEN_NOM:-}" ]; then NOM="$ANCIEN_NOM"; fi
fi

note "$(T "Au programme : arrêter le réveil automatique, puis choisir si la copie iCloud reste." "Plan: stop the automatic wake-up, then choose whether the iCloud copy stays.")"
note "$(T "Tes vidéos locales et tous tes autres fichiers restent en place." "Your local videos and all your other files stay in place.")"

# ------------------------------------------------- 1. le réveil automatique
etape "1/3 $TIRET $(T "Le réveil automatique" "The automatic wake-up")"
PLIST="$HOME/Library/LaunchAgents/com.bobine.watch.plist"
# Même échappement que l'installateur : le plist contient le chemin échappé pour
# XML (un dossier avec &, < ou > reste reconnu comme le nôtre).
echapper_xml() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}
if [ -f "$PLIST" ] && { grep -qF "<string>$(echapper_xml "$VAULT/watch.sh")</string>" "$PLIST" || grep -qxF "$VAULT/watch.sh" "$PLIST"; }; then
  launchctl bootout "gui/$(id -u)/com.bobine.watch" 2>/dev/null || launchctl remove com.bobine.watch 2>/dev/null || true
  rm -f "$PLIST"
  ok "$(T "Réveil retiré (il ne tournera plus toutes les 15 minutes)." "Wake-up removed (it will no longer run every 15 minutes).")"
elif [ -f "$PLIST" ]; then
  note "$(T "Un réveil existe, mais il surveille un autre dossier (le dernier Bobine installé) $TIRET je n'y touche pas." "A wake-up exists, but it watches another folder (the last Bobine installed) $TIRET I am not touching it.")"
else
  note "$(T "Pas de réveil installé $TIRET rien à retirer." "No wake-up installed $TIRET nothing to remove.")"
fi

# La page locale (Demander) est indépendante du réveil. Ne jamais arrêter celle d'un
# autre vault. Même reconnaissance que page-locale.sh (desactiver-demander.sh) ; le
# raccourci « Ma page » et le réglage DEMANDER restent en place, comme tous les fichiers.
PAGE_PLIST="$HOME/Library/LaunchAgents/com.bobine.page.plist"
PY_PAGE=""
for candidat in "$VAULT/.venv/bin/python" python3 python3.13 python3.12 python3.11 python3.10; do
  if command -v "$candidat" >/dev/null 2>&1; then PY_PAGE="$candidat"; break; fi
done
if [ -e "$PAGE_PLIST" ] || [ -L "$PAGE_PLIST" ]; then
  if [ -n "$PY_PAGE" ] && [ ! -L "$PAGE_PLIST" ] && "$PY_PAGE" -B - "$PAGE_PLIST" "$VAULT" <<'PYTHON'
import os
import plistlib
from xml.parsers.expat import ExpatError
import sys
from pathlib import Path
try:
    with open(sys.argv[1], "rb") as stream:
        data = plistlib.load(stream)
    vault = Path(sys.argv[2])
    config = vault / "config.env"
    if config.is_symlink() or (config.exists() and not config.is_file()):
        raise ValueError("configuration non ordinaire")
    sys.path.insert(0, str(vault))
    from enrichir import charger_config
    configured = charger_config(vault).get("VAULT")
    effective = Path(os.path.expandvars(configured)).expanduser() if configured else vault
    if not effective.is_absolute() or any(ord(c) < 32 or ord(c) == 127 for c in str(effective)):
        raise ValueError("chemin ambigu")
    expected = [str(vault / ".venv/bin/python"), str(vault / "page_server.py"),
                "--vault", str(effective), "--local"]
    args = data.get("ProgramArguments")
    # Même dossier sous son chemin affiché ou réel (lien symbolique) : reconnu.
    # Chaque chemin est comparé à SON équivalent ; aucun autre dossier n'est admis.
    meme = (isinstance(args, list) and len(args) == 5 and all(isinstance(a, str) for a in args)
            and args[2] == "--vault" and args[4] == "--local"
            and all(os.path.realpath(args[i]) == os.path.realpath(expected[i]) for i in (0, 1, 3)))
    valid = data.get("Label") == "com.bobine.page" and meme
except (OSError, ValueError, TypeError, AttributeError, ExpatError, RuntimeError, ImportError):
    valid = False
sys.exit(0 if valid else 1)
PYTHON
  then
    launchctl bootout "gui/$(id -u)/com.bobine.page" 2>/dev/null || launchctl remove com.bobine.page 2>/dev/null || true
    rm -f "$PAGE_PLIST"
    ok "$(T "Service de page locale retiré ; les fichiers du vault sont conservés." "Local page service removed; the vault files are kept.")"
  else
    note "$(T "Un service de page existe, mais il n'appartient pas exactement à ce dossier : il est conservé." "A page service exists, but it does not belong exactly to this folder: it is kept.")"
  fi
fi

# ------------------------------------------ 2. la copie iCloud (iPhone)
etape "2/3 $TIRET $(T "La copie iCloud (ta page sur l'iPhone)" "The iCloud copy (your page on the iPhone)")"
ICOPIE="$HOME/Library/Mobile Documents/com~apple~CloudDocs/$NOM"
if [ -f "$ICOPIE/vault.html" ]; then
  note "$(T "(si tu as un autre vault du même nom, il partage cette page.)" "(if you have another vault with the same name, it shares this page.)")"
  if confirmer "$(T "Page trouvée : iCloud Drive → « $NOM » → vault.html. La retirer aussi ?" "Page found: iCloud Drive → \"$NOM\" → vault.html. Remove it too?")" "o"; then
    rm -f "$ICOPIE/vault.html"
    if rmdir "$ICOPIE" 2>/dev/null; then
      ok "$(T "Copie iCloud retirée." "iCloud copy removed.")"
    else
      note "$(T "La page est retirée ; le dossier iCloud contenait d'autres fichiers $TIRET je l'ai laissé." "The page is removed; the iCloud folder contained other files $TIRET I left it.")"
    fi
  else
    note "$(T "D'accord $TIRET la copie iCloud reste en place." "OK $TIRET the iCloud copy stays in place.")"
  fi
else
  note "$(T "Pas de copie iCloud trouvée $TIRET rien à retirer." "No iCloud copy found $TIRET nothing to remove.")"
fi

# --------------------------------------------------- 3. les fichiers conservés
etape "3/3 : $(T "Tes fichiers restent en place" "Your files stay in place")"
note "$(T "Bobine est arrêté pour ce dossier." "Bobine is stopped for this folder.")"
note "$(T "Toutes tes vidéos locales et tes autres fichiers sont conservés." "All your local videos and your other files are kept.")"
note "$(T "Après avoir vérifié son contenu, tu peux supprimer toi-même ce dossier :" "After checking its contents, you can delete this folder yourself:")"
note "$(affiche "$VAULT")"

# ------------------------------------------------------------------- au revoir
echo
if [ -t 1 ]; then
  REMBOBINAGE="$(T "Rembobinage…" "Rewinding…")"
  printf "   ${FONCE}🎞️  %s${FIN}" "$REMBOBINAGE"
  for c in ⣾ ⣽ ⣻ ⢿ ⡿ ⣟ ⣯ ⣷; do
    printf "\r   ${FONCE}🎞️  %s${FIN} ${VIOLET}${c}${FIN}" "$REMBOBINAGE"
    sleep 0.07
  done
  printf "\r%*s\r" 36 ""
fi
printf "${VERT}${GRAS}  ✓ %s${FIN}\n" "$(T "C'est fait : Bobine est arrêté, tes fichiers locaux sont conservés." "Done: Bobine is stopped, your local files are kept.")"
printf "   ${FONCE}(%s https://github.com/wrouhli/bobine)${FIN}\n\n" "$(T "si un jour tu veux revenir :" "if you ever want to come back:")"

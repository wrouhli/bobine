#!/bin/bash
# Bobine (Linux) : indique comment ouvrir ta page (et l'ouvre s'il y a un écran).
# Usage : dans ton dossier Bobine,  ./ouvrir-ma-page.sh
#
# Demander activé et page de CE dossier installée : la démarre si besoin, puis
# affiche son adresse (publique si PAGE_ORIGIN est renseigné, sinon via ssh -L).
# Sinon : affiche le chemin de vault.html (lisible sans serveur). Le navigateur
# n'est lancé que si un écran est disponible (DISPLAY ou WAYLAND_DISPLAY).
# Le script se termine toujours normalement.

set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)" || exit 0
ouvrir_si_ecran() {
  if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$1" >/dev/null 2>&1 || true
  fi
}
if [ ! -f "$SCRIPT_DIR/page-locale.sh" ]; then
  # Sans page-locale.sh, pas de T : la langue est lue ici (environnement, puis config.env).
  _l="${LANGUE_INTERFACE:-$(grep -m1 '^LANGUE_INTERFACE=' "$SCRIPT_DIR/config.env" 2>/dev/null | cut -d= -f2- | tr -d '"')}"
  if [ "$_l" = fr ]; then printf '  Ta page : %s\n' "$SCRIPT_DIR/vault.html"; else printf '  Your page: %s\n' "$SCRIPT_DIR/vault.html"; fi
  ouvrir_si_ecran "$SCRIPT_DIR/vault.html"
  exit 0
fi
# shellcheck source=page-locale.sh
. "$SCRIPT_DIR/page-locale.sh"
cd "$SCRIPT_DIR" 2>/dev/null || true

VAULT_EFFECTIF=""
if choisir_python; then
  VAULT_EFFECTIF="$(resoudre_vault_effectif 2>/dev/null)" || VAULT_EFFECTIF=""
  if [ "$(lire_demander)" = oui ] && [ -f "$UNITE_PAGE" ] && unite_page_appartient "$UNITE_PAGE"; then
    if ! page_active; then
      systemctl --user start bobine-page.service 2>/dev/null || true
      attendre_page || avis "$(T "Ta page met du temps à démarrer : réessaie dans un instant." "Your page is taking a while to start: try again in a moment.")"
    fi
    printf '\n  %s\n' "$(T "Ta page Bobine (avec Demander)" "Your Bobine page (with Ask)")"
    annoncer_adresse
    ouvrir_si_ecran "$ADRESSE_PAGE_LOCALE"
    exit 0
  fi
fi
PAGE="$(page_fichier)"
printf '\n  %s %s\n' "$(T "Ta page Bobine :" "Your Bobine page:")" "$PAGE"
note "$(T "Pour la lire sur ton ordinateur :" "To read it on your computer:")  scp $(id -un 2>/dev/null || echo "$(T toi you)")@$(T ton-serveur your-server):$(printf '%q' "$PAGE") ."
ouvrir_si_ecran "$PAGE"
exit 0

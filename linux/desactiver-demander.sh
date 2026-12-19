#!/bin/bash
# Bobine (Linux) : désactive « Demander ». Ta page reste lisible, sans chat ni profil modifiable.
# Usage : dans ton dossier Bobine,  ./desactiver-demander.sh
# Relançable à tout moment.
#
# Ce que fait le script : DEMANDER=non dans config.env, puis :
#   - page locale créée par activer-demander.sh, sans accès web : arrêtée et retirée ;
#   - page web publique (activer-page-web.sh) : redémarrée, elle reste lisible.
# Une page d'un autre dossier n'est jamais touchée. Aucune donnée n'est supprimée.
# Logique partagée : page-locale.sh.

set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
if [ ! -f "$SCRIPT_DIR/page-locale.sh" ]; then
  # Sans page-locale.sh, pas de T : la langue est lue ici (environnement, puis config.env).
  _l="${LANGUE_INTERFACE:-$(grep -m1 '^LANGUE_INTERFACE=' "$SCRIPT_DIR/config.env" 2>/dev/null | cut -d= -f2- | tr -d '"')}"
  if [ "$_l" = fr ]; then
    printf "  ⚠  Il manque le fichier page-locale.sh dans ce dossier : relance l'installation de Bobine.\n"
  else
    printf "  ⚠  page-locale.sh is missing from this folder: run the Bobine installer again.\n"
  fi
  exit 1
fi
# shellcheck source=page-locale.sh
. "$SCRIPT_DIR/page-locale.sh"
cd "$SCRIPT_DIR" || exit 1

printf '\n  %s\n' "$(T "Bobine : désactivation de Demander" "Bobine: turning off Ask")"
if ! choisir_python; then
  avis "$(T "Python est introuvable : relance l'installation de Bobine." "Python was not found: run the Bobine installer again.")"
  exit 1
fi
desactiver_demander
rc=$?
annoncer_desactivation "$rc"
[ "$rc" -ne 2 ]

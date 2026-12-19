#!/bin/bash
# Bobine : désactive « Demander ». Ta page reste lisible, sans chat ni profil modifiable.
# Usage : dans ton dossier Bobine,  ./desactiver-demander.sh  (ou double-clic sur
# « Désactiver Demander.command »). Relançable à tout moment.
#
# Ce que fait le script : DEMANDER=non dans config.env, arrêt du service de page
# seulement s'il appartient exactement à ce dossier, raccourci « Ma page » vers la
# page fichier. Aucune donnée n'est supprimée. Logique partagée : page-locale.sh.

set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)" || exit 1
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

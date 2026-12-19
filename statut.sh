#!/bin/bash
# Bobine : état du vault en une commande (lecture seule). Voir statut.py.
#   ./statut.sh                   le vault de ce dossier
#   ./statut.sh --vault ~/Bobine  un autre vault
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$SCRIPT_DIR/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"
exec "$PYTHON" "$SCRIPT_DIR/statut.py" "$@"

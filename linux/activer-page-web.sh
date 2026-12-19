#!/bin/bash
# activer-page-web.sh — ouvre ta page Bobine sur Internet (tunnel Cloudflare dédié).
#
# Prérequis : cloudflared installé et connecté au compte (un « cloudflared tunnel
# login » a été fait une fois : il existe un certificat ~/.cloudflared/cert.pem),
# et page_server.py dans le dossier du vault.
#
# Usage :
#   ./activer-page-web.sh bobine.mon-domaine.tld [--vault ~/Bobine] [--tunnel bobine-page]
#
# Le script, sans jamais utiliser sudo :
#   1. crée un mot de passe (PAGE_PASSWORD) et un jeton d'extension (INBOX_TOKEN) si nécessaire,
#      et les note dans config.env ;
#   2. crée (ou réutilise) un tunnel Cloudflare dédié + sa route DNS ;
#   3. installe deux services systemd --user : la page et le tunnel ;
#   4. vérifie que tout répond, puis affiche la ligne de couplage de l'extension Chromium.
# Ton tunnel ssh existant n'est jamais touché : c'est un tunnel à part.

set -u

# Langue des messages : T "texte fr" "texte en" (LANGUE_INTERFACE, anglais par défaut).
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
if [ -f "$SCRIPT_DIR/page-locale.sh" ]; then
  # shellcheck source=page-locale.sh
  . "$SCRIPT_DIR/page-locale.sh"
else
  # Sans page-locale.sh : la variable d'environnement seule décide (config.env n'est pas lu).
  T() { if [ "${LANGUE_INTERFACE:-en}" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
fi
TIRET="$(T $'\xe2\x80\x94' "-")"   # même octets qu'avant en français

HOTE=""; VAULT="$HOME/Bobine"; NOM_TUNNEL="bobine-page"
while [ $# -gt 0 ]; do
  case "$1" in
    --vault)  [ "$#" -ge 2 ] || { T "Il manque le dossier après --vault." "The folder after --vault is missing."; echo; exit 1; }; VAULT="$2"; shift 2 ;;
    --tunnel) [ "$#" -ge 2 ] || { T "Il manque le nom après --tunnel." "The name after --tunnel is missing."; echo; exit 1; }; NOM_TUNNEL="$2"; shift 2 ;;
    -*) echo "$(T "Option inconnue :" "Unknown option:") $1"; exit 1 ;;
    *)  [ -z "$HOTE" ] || { T "Indique un seul hôte public." "Give a single public host."; echo; exit 1; }; HOTE="$1"; shift ;;
  esac
done
if [ -z "$HOTE" ]; then
  echo "$(T "Usage :" "Usage:") ./activer-page-web.sh bobine.mon-domaine.tld [--vault ~/Bobine] [--tunnel bobine-page]"
  exit 1
fi
VAULT="${VAULT/#\~/$HOME}"

ok()   { printf '  ✓ %s\n' "$1"; }
avis() { printf '  ⚠  %s\n' "$1"; }

echo
echo "Bobine $TIRET $(T "accès web :" "web access:") https://$HOTE"

# ------------------------------------------------------------ 1. prérequis
CLOUDFLARED="$(command -v cloudflared || true)"
PYTHON="$(command -v python3 || true)"
if [ -z "$CLOUDFLARED" ]; then avis "$(T "cloudflared introuvable $TIRET installe-le d'abord" "cloudflared not found $TIRET install it first")"; exit 1; fi
if [ -z "$PYTHON" ]; then avis "$(T "python3 introuvable" "python3 not found")"; exit 1; fi
# Un hôte uniquement : pas d'URL, chemin, identifiants ou caractères de contrôle.
if ! HOTE="$("$PYTHON" - "$HOTE" "$NOM_TUNNEL" <<'PYTHON'
import re
import sys
host, tunnel = sys.argv[1:]
labels = host.split(".")
valid = (len(host) <= 253 and len(labels) >= 2 and
         all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
             for label in labels) and
         re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", tunnel))
if not valid:
    sys.exit(1)
print(host.lower())
PYTHON
)"; then
  avis "Indique un hôte public sans https:// ni chemin, et un nom de tunnel simple."
  exit 1
fi
VAULT="$(cd "$VAULT" 2>/dev/null && pwd -P)" || { avis "Dossier du vault introuvable."; exit 1; }
UNIT_DIR="$HOME/.config/systemd/user"
YML="$HOME/.cloudflared/$NOM_TUNNEL.yml"
# Refus avant toute écriture ou modification du tunnel d'un autre vault.
if ! "$PYTHON" - "$UNIT_DIR" "$VAULT" "$YML" "$HOTE" <<'PYTHON'
import shlex
import sys
from pathlib import Path
units, vault, yml = map(Path, sys.argv[1:4])
host = sys.argv[4]
page = units / "bobine-page.service"
tunnel = units / "bobine-tunnel.service"
def command(path):
    if path.is_symlink():
        raise ValueError("lien symbolique")
    lines = [line.split("=", 1)[1].strip() for line in path.read_text().splitlines()
             if line.strip().startswith("ExecStart=")]
    if len(lines) != 1:
        raise ValueError("commande ambiguë")
    return [arg.replace("%%", "%").replace("$$", "$") for arg in shlex.split(lines[0])]
try:
    if any(ord(char) < 32 or ord(char) == 127 for char in str(vault) + str(yml)):
        raise ValueError("caractère de contrôle dans un chemin")
    if page.exists() or page.is_symlink():
        args = command(page)
        if args[1:] != [str(vault / "page_server.py"), "--vault", str(vault)]:
            raise ValueError("autre vault")
    if tunnel.exists() or tunnel.is_symlink():
        if not page.exists():
            raise ValueError("tunnel sans propriétaire connu")
        args = command(tunnel)
        if args[1:] != ["--no-autoupdate", "tunnel", "--config", str(yml), "run"]:
            raise ValueError("autre tunnel")
    if yml.is_symlink():
        raise ValueError("configuration liée")
    if yml.exists():
        content = yml.read_text()
        hosts = [line.split("hostname:", 1)[1].strip().strip('"')
                 for line in content.splitlines() if "hostname:" in line]
        if hosts != [host] or "service: http://127.0.0.1:8786" not in content:
            raise ValueError("configuration du tunnel inconnue")
except (OSError, ValueError, IndexError):
    sys.exit(1)
PYTHON
then
  avis "$(T "Un service ou tunnel existe déjà pour un autre dossier ou a été personnalisé : rien n'est remplacé." "A service or tunnel already exists for another folder or was customised: nothing is replaced.")"
  exit 1
fi
for unite in bobine-page.service bobine-tunnel.service; do
  if [ ! -e "$UNIT_DIR/$unite" ] && [ "$(systemctl --user show -p LoadState --value "$unite" 2>/dev/null)" = loaded ]; then
    avis "$(T "Un service existe ailleurs ($unite) : il est conservé." "A service exists elsewhere ($unite): it is kept.")"
    exit 1
  fi
done
if [ ! -f "$HOME/.cloudflared/cert.pem" ]; then
  avis "$(T "Pas de certificat Cloudflare (~/.cloudflared/cert.pem)." "No Cloudflare certificate (~/.cloudflared/cert.pem).")"
  echo "  $(T "Lance d'abord :" "Run this first:")  cloudflared tunnel login"
  exit 1
fi
if [ ! -f "$VAULT/page_server.py" ]; then
  avis "$(T "page_server.py introuvable dans $VAULT" "page_server.py not found in $VAULT")"
  exit 1
fi
if ! systemctl --user daemon-reload 2>/dev/null; then
  avis "$(T "systemd --user n'est pas disponible ici." "systemd --user is not available here.")"
  exit 1
fi
ok "$(T "prérequis en ordre (cloudflared, python3, certificat, page_server.py)" "prerequisites in order (cloudflared, python3, certificate, page_server.py)")"

# ------------------------------------------------------------ 2. mot de passe
CONFIG="$VAULT/config.env"
# Lecture de texte uniquement. Le secret est généré dans Python, jamais en argument.
# Le remplacement atomique garde tous les réglages sans ouvrir une fenêtre en 644.
if ! MDP_NOUVEAU="$("$PYTHON" - "$CONFIG" "https://$HOTE" <<'PYTHON'
import os
import re
import secrets
import stat
import sys
import tempfile
from pathlib import Path
config = Path(sys.argv[1])
try:
    if config.is_symlink() or (config.exists() and not stat.S_ISREG(config.stat().st_mode)):
        raise ValueError("config.env doit être un fichier ordinaire")
    text = config.read_text(encoding="utf-8") if config.exists() else ""
    lines = text.splitlines(keepends=True)
    passwords = [line.split("=", 1)[1].strip().strip('"').strip("'") for line in lines
                 if re.match(r"^\s*PAGE_PASSWORD\s*=", line)]
    if len(passwords) > 1:
        raise ValueError("plusieurs mots de passe configurés")
    new = secrets.token_hex(16) if not passwords or not passwords[0] else ""
    # Jeton de l'extension Chromium : créé une seule fois, jamais modifié ensuite.
    jetons = [line.split("=", 1)[1].strip().strip('"').strip("'") for line in lines
              if re.match(r"^\s*INBOX_TOKEN\s*=", line)]
    nouveau_jeton = secrets.token_hex(16) if not any(jetons) else ""
    kept = [line for line in lines if not re.match(r"^\s*PAGE_ORIGIN\s*=", line)
            and not (new and re.match(r"^\s*PAGE_PASSWORD\s*=", line))
            and not (nouveau_jeton and re.match(r"^\s*INBOX_TOKEN\s*=", line))]
    updated = "".join(kept)
    if updated and not updated.endswith("\n"):
        updated += "\n"
    if new:
        updated += 'PAGE_PASSWORD="' + new + '"\n'
    if nouveau_jeton:
        updated += 'INBOX_TOKEN="' + nouveau_jeton + '"\n'
    updated += 'PAGE_ORIGIN="' + sys.argv[2] + '"\n'
    fd, temp = tempfile.mkstemp(prefix=".config-page-", dir=config.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, config)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print(new)
except (OSError, ValueError):
    fr = os.environ.get("LANGUE_INTERFACE") == "fr"
    print("Impossible de mettre à jour config.env en sécurité." if fr else "Unable to update config.env safely.", file=sys.stderr)
    sys.exit(1)
PYTHON
)"; then
  avis "$(T "Configuration conservée : vérifie config.env avant de réessayer." "Configuration kept: check config.env before trying again.")"
  exit 1
fi
if [ -n "$MDP_NOUVEAU" ]; then
  ok "$(T "mot de passe créé dans config.env (lisible par toi seul)" "password created in config.env (readable by you only)")"
else
  ok "$(T "mot de passe conservé dans config.env (lisible par toi seul)" "password kept in config.env (readable by you only)")"
fi
ok "$(T "origine publique enregistrée :" "public origin saved:") https://$HOTE"
# Jeton de l'extension : lu dans config.env, jamais passé en argument ni affiché ici.
if ! "$PYTHON" - "$CONFIG" <<'PYTHON'
import re
import sys
from pathlib import Path
for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    if re.match(r"^\s*INBOX_TOKEN\s*=", line) and line.split("=", 1)[1].strip().strip('"').strip("'"):
        sys.exit(0)
sys.exit(1)
PYTHON
then
  avis "$(T "INBOX_TOKEN introuvable dans config.env : l'extension ne pourra pas se connecter." "INBOX_TOKEN not found in config.env: the extension will not be able to connect.")"
  exit 1
fi
ok "$(T "jeton de l'extension présent dans config.env (INBOX_TOKEN)" "extension token present in config.env (INBOX_TOKEN)")"

# ------------------------------------------------------------ 3. le tunnel
if cloudflared tunnel list 2>/dev/null | awk -v n="$NOM_TUNNEL" '$2==n {trouve=1} END {exit !trouve}'; then
  ok "$(T "tunnel « $NOM_TUNNEL » déjà présent" "tunnel \"$NOM_TUNNEL\" already present")"
else
  cloudflared tunnel create "$NOM_TUNNEL" >/dev/null && ok "$(T "tunnel « $NOM_TUNNEL » créé" "tunnel \"$NOM_TUNNEL\" created")"
fi
UUID="$(cloudflared tunnel list 2>/dev/null | awk -v n="$NOM_TUNNEL" '$2==n {print $1; exit}')"
if [ -z "$UUID" ]; then avis "$(T "impossible de retrouver l'identifiant du tunnel" "cannot find the tunnel identifier")"; exit 1; fi

# NB : on donne toujours l'UUID au « route dns » — le CLI peut confondre les
# tunnels quand on lui passe un nom (bug vu en vrai : CNAME vers un autre tunnel).
if cloudflared tunnel route dns --overwrite-dns "$UUID" "$HOTE" >/dev/null 2>&1; then
  ok "route DNS → $HOTE"
else
  avis "$(T "la route DNS a échoué $TIRET vérifie que le domaine est bien dans ton compte Cloudflare" "the DNS route failed $TIRET check that the domain is in your Cloudflare account")"
fi

# ------------------------------------------------------------ 4. les services
# Arguments distincts et échappés pour systemd, y compris espaces, % et $.
if ! "$PYTHON" - "$UNIT_DIR" "$VAULT" "$YML" "$HOTE" "$UUID" "$PYTHON" "$CLOUDFLARED" <<'PYTHON'
import json
import os
import tempfile
import sys
from pathlib import Path
units, vault, yml = map(Path, sys.argv[1:4])
host, uuid, python, cloudflared = sys.argv[4:]
def arg(value):
    value = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return '"' + value + '"'
def write(path, text):
    if path.is_symlink():
        raise ValueError("lien symbolique")
    fd, temp = tempfile.mkstemp(prefix=".bobine-page-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
try:
    units.mkdir(parents=True, exist_ok=True)
    write(yml, "tunnel: " + json.dumps(uuid) + "\ncredentials-file: " +
          json.dumps(str(yml.parent / (uuid + ".json"))) + "\ningress:\n  - hostname: " +
          json.dumps(host) + "\n    service: http://127.0.0.1:8786\n  - service: http_status:404\n")
    page_args = [python, vault / "page_server.py", "--vault", vault]
    write(units / "bobine-page.service", "[Unit]\nDescription=Bobine : page avec mot de passe\n\n"
          "[Service]\nType=simple\nExecStart=" + " ".join(map(arg, page_args)) +
          "\nRestart=on-failure\nNoNewPrivileges=true\n\n[Install]\nWantedBy=default.target\n")
    tunnel_args = [cloudflared, "--no-autoupdate", "tunnel", "--config", yml, "run"]
    write(units / "bobine-tunnel.service", "[Unit]\nDescription=Bobine : tunnel de la page\n"
          "After=network-online.target\nWants=network-online.target\n\n[Service]\nType=simple\nExecStart=" +
          " ".join(map(arg, tunnel_args)) + "\nRestart=on-failure\n\n[Install]\nWantedBy=default.target\n")
except (OSError, ValueError):
    fr = os.environ.get("LANGUE_INTERFACE") == "fr"
    print("Impossible d'écrire les services en sécurité." if fr else "Unable to write the services safely.", file=sys.stderr)
    sys.exit(1)
PYTHON
then
  avis "$(T "Services non installés : vérifie les fichiers existants." "Services not installed: check the existing files.")"
  exit 1
fi
ok "$(T "configuration du tunnel écrite" "tunnel configuration written") ($YML)"
systemctl --user daemon-reload
systemctl --user enable --now bobine-page.service bobine-tunnel.service 2>/dev/null || true
systemctl --user restart bobine-page.service bobine-tunnel.service 2>/dev/null || true
sleep 3
ok "$(T "services installés" "services installed") ($UNIT_DIR)"

# ------------------------------------------------------------ 5. vérifications
if systemctl --user is-active --quiet bobine-page.service; then ok "$(T "page : active" "page: active")"; else avis "$(T "page : inactive" "page: inactive")"; fi
if systemctl --user is-active --quiet bobine-tunnel.service; then ok "$(T "tunnel : actif" "tunnel: active")"; else avis "$(T "tunnel : inactif" "tunnel: inactive")"; fi
CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8786/health 2>/dev/null || true)"
if [ "$CODE" = "200" ]; then ok "$(T "page locale : 200" "local page: 200")"; else avis "$(T "page locale :" "local page:") $CODE"; fi
CODE_PUB="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "https://$HOTE/" 2>/dev/null || true)"
if [ "$CODE_PUB" = "401" ]; then ok "$(T "page publique : 401 (protégée par mot de passe)" "public page: 401 (protected by a password)")"; else avis "$(T "page publique : $CODE_PUB (attendu 401 $TIRET si 404, relance le script)" "public page: $CODE_PUB (expected 401 $TIRET if 404, run the script again)")"; fi

echo
if [ -n "$MDP_NOUVEAU" ]; then
  echo "  ➜ $(T "TON MOT DE PASSE (note-le, le navigateur te le demandera) :" "YOUR PASSWORD (write it down, the browser will ask for it):") $MDP_NOUVEAU"
  echo "    $(T "(il est aussi dans $CONFIG, ligne PAGE_PASSWORD $TIRET modifiable à tout moment)" "(it is also in $CONFIG, line PAGE_PASSWORD $TIRET editable at any time)")"
else
  echo "  ➜ $(T "Mot de passe : celui déjà présent dans $CONFIG (ligne PAGE_PASSWORD)" "Password: the one already in $CONFIG (line PAGE_PASSWORD)")"
fi
echo
echo "  $(T "Ouvre :" "Open:")  https://$HOTE"
# Ligne de couplage de l'extension : https://<hôte>/push/<jeton> (jeton relu dans config.env).
LIGNE_EXTENSION="$("$PYTHON" - "$CONFIG" "$HOTE" <<'PYTHON'
import re
import sys
from pathlib import Path
from urllib.parse import quote
for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    if re.match(r"^\s*INBOX_TOKEN\s*=", line):
        jeton = line.split("=", 1)[1].strip().strip('"').strip("'")
        if jeton:
            print("https://" + sys.argv[2] + "/push/" + quote(jeton, safe=""))
            break
PYTHON
)"
if [ -n "$LIGNE_EXTENSION" ]; then
  echo
  echo "  $(T "Extension Chrome (ordinateur)" "Chrome extension (desktop)")"
  echo "    $(T "Colle cette ligne dans l'extension :" "Paste this line into the extension:") $LIGNE_EXTENSION"
  echo "    $(T "Puis clique sur Connecter. Sur la page d'une vidéo, un clic sur l'icône l'envoie à Bobine." "Then click Connect. On a video page, one click on the icon sends it to Bobine.")"
else
  avis "$(T "ligne de couplage de l'extension indisponible : vérifie INBOX_TOKEN dans $CONFIG" "extension pairing line unavailable: check INBOX_TOKEN in $CONFIG")"
fi
echo
echo "  $(T "Pour tout retirer :" "To remove everything:")"
echo "    systemctl --user disable --now bobine-page.service bobine-tunnel.service"
echo "    cloudflared tunnel delete $NOM_TUNNEL"

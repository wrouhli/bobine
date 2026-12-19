# Bobine: Linux edition (server or VPS)

<sub>🌍 <a href="README.md">Français</a> · <b>English</b></sub>

**Your saved Reels, and any TikTok/YouTube video, become a local knowledge base you can search and question. On your machine, at home.**

The Linux/VPS edition of the [Bobine](https://github.com/wrouhli/bobine) project: it lives in the `linux/` folder of the repository and shares its core (ingestion, transcription, summaries, pages) with the Mac edition. Here, Bobine lives on a server: a small VPS, a machine at home, an old Linux laptop. No iCloud, no double-click: a systemd timer, an instant run when a link arrives, and a local inbox.

> **Status: first port.** The core (ingestion, transcription, summaries, pages, map) is the same code as the Mac version; only the installation and the wake-up differ. Tested primarily on Debian (aarch64 included).

## How it works

    links → inbox.txt → wake-up (right away, otherwise 15 min) → cards (raw/) → summaries → vault.html

1. You drop a link into `inbox.txt` (by hand, over `ssh`, or via the small optional HTTP server);
2. As soon as a link lands in the inbox (otherwise every 15 minutes, as a safety net), Bobine checks it: downloads, transcribes, writes a card into `raw/`;
3. With an API key: summary + topics → `index.md`, and a memo per video → `memos/` (with a "For you" block if you filled in `Mon profil.txt`, optional; the installer offers to write it);
4. `vault.html` (list) and `graph.html` (topic map) are regenerated.

*Without an API key: cards appear on the page right away, marked "(summary pending)", and Bobine replaces them with real summaries as soon as you add a key.*

## Requirements

- Linux with systemd (Debian 12+/Ubuntu 22.04+ and friends; aarch64 ok);
- Python 3.10+ with venv: `sudo apt install python3 python3-venv` (recent Debian: the versioned package, e.g. `python3.13-venv`);
- ffmpeg: `sudo apt install ffmpeg`;
- ~2 GB free (the transcription model downloads on the first run).

## Installation

Copy the folder to the server, then run the installer:

    rsync -av ~/bobine-linux/ my-server:~/bobine-linux/     # or scp -r
    ssh my-server
    cd ~/bobine-linux && ./install-linux.sh

The installer guides you: vault name, location, API key (optional), systemd wake-up. It never asks for root rights, except if you accept installing ffmpeg via apt.

## Sending a link

Three ways, all writing into the same inbox (`inbox.txt`):

**1. Directly on the server:**

    echo 'https://www.instagram.com/reel/Cxyz123AbCd/' >> ~/Bobine/inbox.txt

**2. From your computer, over ssh:**

    ssh my-server "echo 'https://youtu.be/jNQXAC9IVRw' >> ~/Bobine/inbox.txt"

**3. Over HTTP, from anywhere (optional link server):** see the next section.

Anything already processed is ignored automatically: old links can stay in the inbox.

## The wake-up

    systemctl --user list-timers bobine-watch.timer   # next run
    systemctl --user start bobine-watch.service       # trigger it right now
    tail -f ~/Bobine/logs/watch.log                   # what's happening

No need to wait for the next quarter hour: as soon as a link is pushed or
dropped into the inbox, the wake-up runs right away (systemd unit
`bobine-watch.path`, enabled at install time). The 15-minute timer stays as a
safety net (a drop while a run is in progress, a reboot...). Status:
`systemctl --user status bobine-watch.path`

Without systemd (or if in doubt), the cron equivalent:

    */15 * * * * /bin/bash ~/Bobine/watch-linux.sh >/dev/null 2>&1

## The link server (optional)

A tiny HTTP server (Python standard library, zero dependencies) that accepts your links over POST: handy from a phone shortcut:

    cd ~/Bobine
    openssl rand -hex 16                     # create a token…
    # … put it in config.env:  INBOX_TOKEN="…"
    .venv/bin/python inbox_server.py --vault ~/Bobine

Test (the server listens on 127.0.0.1:8785 by default):

    curl -X POST -H "Authorization: Bearer ***" \
         -d 'https://youtu.be/jNQXAC9IVRw' http://127.0.0.1:8785/push

To use it remotely, expose it properly via your tunnel (Cloudflare Tunnel, Tailscale) or a password-protected proxy (Caddy, nginx): **never this port in the open on the internet**. A systemd service template is provided in `systemd/bobine-inbox.service`.

Prefer the `Authorization: Bearer …` header. The server also accepts the token in the address (`/push/TOKEN` or `?token=…`) for shortcuts that cannot set headers; Bobine masks it in its own log, but a proxy or tunnel in front may still record full addresses.

## Sending from an iPhone or a desktop browser

**iPhone shortcut** (Shortcuts app):

1. **+**, then the **Get Contents of URL** action;
2. URL: `https://YOUR-SERVER/push/TOKEN` (your `INBOX_TOKEN` in place of `TOKEN`), method **POST**;
3. body: **JSON** mode, one key of your choice whose value is the **Shortcut Input** variable;
4. ⓘ, then turn on **Show in Share Sheet**, accepted types: **URLs**;
5. name it **Envoyer à Bobine**.

In Instagram, TikTok or YouTube: **Share → Envoyer à Bobine**.
**Facebook** (iOS app) opens its own share panel instead of the iOS sheet: the
shortcut does not show there, which is Facebook's behaviour, not a Bobine bug.
Two workarounds: **Share → More / Share to…** when offered, or **Copy link**
then a second shortcut that reads the clipboard (duplicate "Envoyer à Bobine",
add **Get Clipboard** first and use that variable instead of the shortcut
input; run it from the Home Screen, the side button or Siri). Opening the page
in Safari also gives the full iOS share sheet.

**Desktop bookmark**: create a bookmark named for instance "Envoyer à Bobine"
whose address is

    javascript:fetch('https://YOUR-SERVER/push/TOKEN',{method:'POST',mode:'no-cors',body:location.href})

On a video page, one click on the bookmark sends the current address to
`inbox.txt`. The token is the one from the shortcut. `mode:'no-cors'` is
required: the server does not answer cross-site preflight requests (OPTIONS),
which an `Authorization` header would trigger instead.

## Chromium extension (Chrome, Edge, Brave)

To send a page from a desktop browser with one click on an icon, instead of
creating a bookmark and hunting for it in the bookmarks bar. The extension lives
in `extension/` in this folder. No file to edit, no token to craft: the same
HTTPS domain that serves your page also takes the links.

1. On the server, `./activer-page-web.sh your-domain.tld` opens your page and
   prints a pairing line at the end, `https://your-domain.tld/push/TOKEN` (the
   `INBOX_TOKEN` is created in `config.env` if missing, then kept: running the
   script again prints the same line);
2. in Chrome, open `chrome://extensions` (Edge: `edge://extensions`), turn on
   **Developer mode**, **Load unpacked**, then pick the `extension/` folder of
   the repo;
3. click the **Send to Bobine** icon, paste the pairing line, then click
   **Connect**. The extension answers "Connected to https://your-domain.tld",
   "Token refused by the server" or "Server unreachable". It speaks English by
   default and French when your browser is set to French (`_locales/`).

A bare domain (`your-domain.tld`) is accepted in the field, with the token typed
under "Manual settings" (server address, token, **Save**, **Test the
connection**). The extension can also point at `inbox_server.py` (same token and
`/push` route; `/health` also checks the token sent as Bearer).

On a video page, one click on the icon sends the current address to `inbox.txt`:

- green `OK` badge: link added (the server answers 202);
- orange `?` badge: no link recognised on the page (400);
- red `!` badge: token refused (401);
- red `X` badge: server unreachable or other answer, the detail shows on hover.

The extension asks for `activeTab` (read the tab address on click) and access
to http/https addresses to reach your server. The token stays in the browser's
local storage.

Limit: if your domain sits behind Cloudflare Access, the extension has no
session cookie and will be blocked. Add a Bypass rule for the `/push` and
`/health` paths, or use another hostname for link delivery. `/push` does not ask
for the page password: it authenticates with `INBOX_TOKEN` only.

Nothing changes on the phone: iOS does not accept Chromium extensions and the
Facebook app opens its own share panel. Keep the iPhone shortcut and the
bookmarklet.

## Viewing the page

`vault.html` (and `graph.html`) live in the vault folder. A few options:

    # read it from your workstation, through an ssh tunnel
    ssh -L 8080:127.0.0.1:8080 my-server
    # (on the server: cd ~/Bobine && .venv/bin/python -m http.server 8080 --bind 127.0.0.1)
    # → then http://127.0.0.1:8080/vault.html

Or simply bring the file over: `scp my-server:~/Bobine/vault.html .`

**Remotely, with a password:** `page_server.py` serves ONLY `vault.html` and `graph.html` (never your cards or your config), protected by a password:

    cd ~/Bobine
    openssl rand -hex 16                     # create a password…
    # … put it in config.env:  PAGE_PASSWORD="…"
    .venv/bin/python page_server.py          # listens on 127.0.0.1:8786

Combined with a tunnel (Cloudflare Tunnel, Tailscale…), the page becomes an address you can reach from anywhere, phone included. systemd service templates provided: `systemd/bobine-page.service` (the page) and `systemd/bobine-tunnel.service` (the dedicated Cloudflare tunnel). The script `activer-page-web.sh my-domain.tld` automates the whole setup (password, dedicated tunnel, services), without sudo.

Protected by Cloudflare Access (or another gatekeeper upstream)? Start the page with `--sans-mot-de-passe`: Cloudflare is the door, and the page no longer asks for anything (add the option to the ExecStart line of your service).

## Ask from the page

Demander is opt-in: the last question of `install-linux.sh` offers it, and you can change your mind at any time with `./activer-demander.sh` or `./desactiver-demander.sh` (no reinstall). `./ouvrir-ma-page.sh` starts the page if needed and prints its address. When off, the page stays readable (including through your public address); only chat and profile editing go away. Without a public page, `activer-demander.sh` installs a local, password-protected page, reachable with `ssh -L 8786:127.0.0.1:8786`.

With your existing summary API key, open **Ask** at your usual Bobine address. Answers use excerpts from up to five source cards by default and link back to them. Starting from a card restricts the question to that video. Conversation history lives only in the tab. Set `DEMANDER_FICHES` in `config.env` to a limit from 5 to 10. Changes apply to the next question.

Existing installations: add `PAGE_ORIGIN=https://your-bobine-host` to `config.env` (exact origin, no path or trailing slash), then restart the page service after updating and regenerating the page. New activations through `activer-page-web.sh` set it automatically. Your tunnel must preserve the public Host header. Keep the password or upstream protection: origin checks are not authentication.

Standalone/downloaded HTML and ordinary static file servers remain read-only. Request limits also protect the public address and survive restarts. No direct access to raw cards, configuration or private counters is added. The profile can be edited from the page (**Profil**, Save button) with the same protections as Demander; no API key needed. `Mon profil.txt` can still be edited by hand.

See the [verification and migration guide (French)](../docs/demander-verification.md). Back up before deployment.

## Crush (bonus)

[Crush](https://charm.sh/crush) is an AI assistant for the terminal: launched in the vault folder, it reads your cards to answer ("Which videos talk about cooking?"). The installer prepares its settings file (`.crushrc`, read-only, with your key: Crush can read and search your cards, but its tools for editing files, running commands or going online are removed); you only need to install it, from the Charm repository:

    sudo mkdir -p /etc/apt/keyrings
    curl -fsSL https://repo.charm.sh/apt/gpg.key | sudo gpg --dearmor -o /etc/apt/keyrings/charm.gpg
    echo "deb [signed-by=/etc/apt/keyrings/charm.gpg] https://repo.charm.sh/apt/ * *" | sudo tee /etc/apt/sources.list.d/charm.list
    sudo apt update && sudo apt install crush
    # then, in the vault folder:  crush

## Updating

Copy the new version to the server (`scp -r linux/ my-server:~/bobine-new`), then run `./install-linux.sh` from that new folder and give your current Bobine folder as the location. The installer recognizes it and offers an update: only program files are replaced, your cards and `config.env` stay untouched, and the previous files are kept in `.bobine-sauvegarde-<date>`. The wake-up and the page are reinstalled as they were. Keep `PAGE_ORIGIN` and your tunnel as they are.

## Maintenance

- **Check the vault status**: `./statut.sh` shows in one go the schedule (systemd or cron: active, inactive, not installed), the last run, indexed cards and pending summaries, whether the summary key is present (never its value), the latest failures from `journal.json` (tokens masked) and the path of `logs/watch.log`. Read-only: nothing is created or modified. Another folder: `./statut.sh --vault ~/Bobine`.
- **Update yt-dlp** (Instagram breaks often): `.venv/bin/pip install -U yt-dlp`
- **Instagram cookies**: if downloads fail, export a `cookies.txt` (extension "Get cookies.txt LOCALLY") from your desktop browser, copy it to the server, and point `COOKIES=` at it in `config.env`. YouTube works without cookies. Facebook: public videos (`facebook.com` links, Reels, `fb.watch`) work without cookies; private groups and some Reels need the same `cookies.txt`, exported from a logged-in Facebook session.
- **Slow transcription?** That's normal on a small server: every video goes through Whisper (the "small" model), from a few dozen seconds to a few minutes depending on the machine. The ceilings (15 videos per run, 50 per day) smooth the load.

## Troubleshooting

- **Nothing happens** → `tail -50 ~/Bobine/logs/watch.log`; check the inbox (`ls -la ~/Bobine/inbox.txt`) and the timer (`systemctl --user list-timers`).
- **Summaries don't come through** → no API key in `config.env` (optional; check with `.venv/bin/python enrichir.py --dry-run`). With a key, cards stay "(summary pending)" and `logs/watch.log` shows the provider's message (key refused, no credit, retired model: set `API_MODEL=…`). Bobine retries at every run and calls `NOTIF_CMD` if it lasts about an hour.
- **Summaries in English** → add `LANGUE_RESUMES=en` to `config.env` (the interface language is separate: `LANGUE_INTERFACE=en` by default, `fr` for French; the installer first asks `Language / Langue [EN]`).
- **systemd --user unavailable** → use the cron line above.
- **Dependency install fails** → `logs/install.log`; on small machines, some package builds need a system package (`sudo apt install build-essential python3-dev`).

## Uninstalling

Your local files are never deleted automatically. Once you have checked the folder, you can remove it yourself if you no longer need it.

    ./desinstaller-linux.sh     # stops background services; keeps your library and all local files

## Differences from the Mac version

| | Mac | Linux (here) |
|---|---|---|
| Wake-up | launchd | systemd (or cron) |
| Inbox | iPhone shortcut + iCloud | `inbox.txt` (ssh, echo, HTTP) |
| Notifications | macOS Notification Center | `NOTIF_CMD` option (ntfy, etc.) |
| Page on phone | iCloud copy | URL served by your machine (tunnel/proxy) |
| Installation | double-click `.command` | `./install-linux.sh` |

The rest (ingestion, Instagram import filter, transcription, summaries, pages, map) is the same code as Bobine for Mac.

---

Bobine, written and directed by Wahid Rouhli · [github.com/wrouhli/bobine](https://github.com/wrouhli/bobine)

# Security

🌍 [Français](SECURITY.fr.md) · **English**

## Reporting a vulnerability

Bobine is **local-first**: no server of ours, no account, no telemetry. The risks mainly concern your machine, your vault, and the pieces you choose to expose (the remote page, the link server).

If you think you have found a security problem, please **do not open a public issue**:

- use [GitHub private reporting](https://github.com/wrouhli/bobine/security/advisories/new) (Security tab, then "Report a vulnerability");
- or contact the author, [@wrouhli](https://github.com/wrouhli).

You will get a quick answer, and credit if you wish.

## Scope

**In scope:** `ingest.py`, `enrichir.py`, `filtre.py`, `generate_page.py`, `graphe.py`, `watch.sh`, `install.sh`, `desinstaller.sh`, and the `linux/` edition (including the optional small servers `inbox_server.py` and `page_server.py`). Content coming from videos or from the AI model that ends up in the pages is in scope too.

**Out of scope:** dependencies (yt-dlp, faster-whisper, gallery-dl, Crush…), to be reported to their own projects, and any service deliberately exposed without a password or upstream protection.

## Supported versions

Only the latest [release](https://github.com/wrouhli/bobine/releases) and the `main` branch are supported.

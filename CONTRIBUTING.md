# Contributing to Bobine

🌍 [Français](CONTRIBUTING.fr.md) · **English**

Thanks for wanting to help! 🎞️ A few simple principles to keep it pleasant.

## The spirit

Bobine is made for **everyday people**: clear interface messages (English by default, French on request), zero jargon, zero needless dependencies. A feature that complicates the installation or requires an online account is unlikely to be accepted.

## Proposing something

- **A bug** (a video that doesn't go through, a weird message) → open an issue with: what you did, what happened, and if possible the last 20 lines of `logs/watch.log`.
- **An idea** → open an issue too, explaining *who* it is useful for.
- **Code** → a direct pull request is the simplest. Just describe why.

## Code style

- Plain Python, standard library first. No framework.
- Code and comments are written in French.
- Text shown to the user (installers, pages, messages) exists in `en` and `fr`, selected by `LANGUE_INTERFACE` in `config.env`: without that key the interface is English, `LANGUE_INTERFACE=fr` gives French. The installers first ask `Language / Langue [EN]` and write the answer to `config.env`. Every new visible sentence must be provided in both languages, and the existing French output must not change. (`LANGUE_RESUMES`, the language of the summaries, is a separate setting.)
- Commit messages are written in English.
- Scripts must keep working when no API key is set.

## Golden rules

- **No personal data** in the repo (notes, logs, journals, keys…).
- **Never commit a secret** (API key, tokens).
- Keep the existing safeguards (download limits, retries): they protect users.

## Test before sending

The simplest way: an empty folder, a clone inside it, and run `./install.sh`: Bobine knows how to install itself in a sandbox. On the working repo: `.venv/bin/python enrichir.py --dry-run` for a quick test.

## Running the tests

No dependency to install (standard library only):

    python3 -m unittest discover -s tests

They cover subtitle cleaning (SRT/VTT), ID extraction and canonical link form, filename safety, the journal (recovery from a damaged file), summaries (keyless mode, service failures, trapped answers), pages (safe links, markers, trapped index), how shell scripts read `config.env`, and the import filter (`filtre.py`: Instagram export, filtres.yaml, ranking). Every pull request runs them automatically (GitHub Actions, Python 3.10 and 3.12). If you have `pytest`, `pytest tests/` works too.

The **Linux edition** (`linux/`) has its own suite next to it:

    python3 -m unittest discover -s linux/tests

Also run `shellcheck -S warning` on the shell scripts and `ruff check --select F,B` on the Python before sending (`pip install ruff`). These checks pass locally; adding them to the CI is proposed in the audit PR.

The CI runs both suites, and checks that the shared core files (ingestion, enrichir, pages, common tests…) stay **bit-for-bit identical** between the root and `linux/`: a guard against drift.

Thank you! 🙏

# Clinical Trial Watch

[한국어](./README.ko.md) | [English](./README.md)

[![Daily update](https://github.com/partrita/clinicaltrial-watch/actions/workflows/daily-watch.yml/badge.svg)](https://github.com/partrita/clinicaltrial-watch/actions/workflows/daily-watch.yml)
[![License](https://img.shields.io/github/license/partrita/clinicaltrial-watch.svg)](https://github.com/partrita/clinicaltrial-watch/blob/main/LICENSE)
[![Live demo](https://img.shields.io/badge/live%20demo-visit-2ea44f)](https://partrita.github.io/clinicaltrial-watch/)

![](./screenshot.png)

`clinicaltrial-watch` monitors the trials you care about on [ClinicalTrials.gov](https://clinicaltrials.gov/) and publishes every change as a Quarto website. It is built for target-level tracking in drug development: pick the targets, let it discover and crawl the matching trials, and read a before/after history of what moved.

**Live site (English, default):** <https://partrita.github.io/clinicaltrial-watch/>  
**한국어 사이트:** <https://partrita.github.io/clinicaltrial-watch/ko/>

## Languages

The website is **English by default** at the root URL. A **Korean** version of the whole site (home, target dashboards, per-trial history pages and About) is published under `/ko/`, and every page has a language switch in the navbar (`한국어` ↔ `English`).

Both versions are generated from the same data on every run (`src/generate_target_pages.py`): English pages at `index.qmd`, `targets/`, `trials/` with `_quarto.yml`, and Korean pages at `ko/index.qmd`, `ko/targets/`, `ko/trials/` with `ko/_quarto.yml`. `pixi run render` builds both sites (`quarto render && quarto render ko`) into `docs/` and `docs/ko/`.

## Features

- **Auto-discovery** — searches the ClinicalTrials.gov API for every target listed in `trials.yaml` and adds newly appearing trials automatically.
- **Fuzzy NCT lookup** — finds a trial from a rough title, a target spelling variant (`B7H3` / `B7-H3`) or a mistyped NCT number instead of requiring the exact code. Suggestions are printed for a human to confirm; nothing is added or deleted automatically.
- **Scheduled crawling** — pulls the latest data from the ClinicalTrials.gov API v2 on a schedule.
- **Change detection** — compares each run against the previous snapshot and tracks recruitment status, phase, primary completion date and other fields with `deepdiff`.
- **Per-trial history** — every NCT ID gets its own page with a full before/after table, alongside the per-target summaries.
- **Publishing** — GitHub Actions runs the pipeline daily and only redeploys the Quarto site when something actually changed.
- **Data hygiene** — mistyped trials can be removed with their snapshots and history in one command; bulk additions come from CSV.

## Repository layout

- `src/` — the pipeline
  - `auto_discover_trials.py` — discover new trials for configured targets and update `trials.yaml`
  - `nct_search.py` — fuzzy search for NCT codes (typos, spelling variants, partial titles)
  - `crawler.py` — ClinicalTrials.gov API client
  - `diff_engine.py` — snapshot comparison and report generation
  - `main.py` — orchestration of one full run
  - `generate_target_pages.py` — generate the Quarto pages for targets and individual trials in English (root) and Korean (`ko/`)
  - `manage_trials.py` — remove a trial and clean up its data
  - `update_trials_from_csv.py` — add trials in bulk from a CSV
- `data/snapshots/` — latest JSON snapshot per trial
- `data/history/` — every detected change
- `index.qmd`, `about.qmd`, `_quarto.yml` — English (default) site sources; `index.qmd` and `_quarto.yml` are regenerated on each run
- `targets/`, `trials/` — generated English Quarto pages
- `ko/` — Korean site (a separate Quarto project that renders into `docs/ko/`): generated `index.qmd`, `targets/`, `trials/`, `_quarto.yml`, plus the hand-written `about.qmd`
- `trials.yaml` — the list of targets and trials being watched
- `.github/workflows/daily-watch.yml` — the daily automation

## Getting started

Dependencies are managed with [pixi](https://pixi.sh/).

```bash
# install the environment
pixi install

# (optional) discover new trials for the configured targets
pixi run python src/auto_discover_trials.py

# run one monitoring cycle (also regenerates the English and Korean pages)
pixi run start

# render both Quarto sites: English at docs/, Korean at docs/ko/
pixi run render

# preview the Quarto website locally
pixi run preview
```

### Finding an NCT code (fuzzy search)

```bash
# by target or part of a title (searches ClinicalTrials.gov and trials.yaml)
pixi run search "b7h3 car-t"

# correct a mistyped NCT code (NCT0489579 → NCT04895709)
pixi run python src/nct_search.py "NCT0489579"

# offline: only look inside the trials already tracked in trials.yaml
pixi run python src/nct_search.py --local "lm108"
```

Options: `--limit/-n` (result count, default 10), `--threshold/-t` (minimum similarity 0–1, default 0.55; 0.75 for code lookup), `--variants` (show the query variants that were tried), `--json`.

The score (0–1) combines NCT-number similarity, trial title and intervention names. Suggested codes are output only — `trials.yaml` is never edited automatically.

`src/auto_discover_trials.py` uses the same logic: it also searches hyphen/space variants of a target name and near-spellings of existing targets, and only adds a trial found that way when the target is actually mentioned in the title or intervention. Pass `--no-fuzzy` for the old exact-keyword behaviour.

### Adding trials in bulk

```bash
# add the trials in a CSV (columns: NCT Number, Study Title) to an existing target
pixi run python src/update_trials_from_csv.py --target CCR8 --csv data/ctg-studies.csv

# create a new target and fill it
pixi run python src/update_trials_from_csv.py --target TIGIT --csv data/ctg-studies_tigit.csv
```

Options: `--target/-t` (required), `--csv/-c` (default `data/ctg-studies.csv`), `--replace` (replace instead of append).

### Removing a trial

```bash
# remove one NCT ID and clean up its snapshot and history
pixi run python src/manage_trials.py remove --id NCT12345678 --cleanup
```

If the code is not found, the closest tracked codes are suggested — nothing is deleted without an exact match.

## Tech stack

- Python 3.11+, dependencies managed with pixi
- `requests`, `deepdiff`, `PyYAML`, `pandas`, `plotly`
- Quarto for the published site, GitHub Pages for hosting, GitHub Actions for the schedule
- `pytest` for tests (`pixi run test`)
- Languages: English (default, `/`) and Korean (optional, `/ko/`)

## License

MIT — see [LICENSE](LICENSE).

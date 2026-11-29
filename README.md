# VendorChain

Multi-user third-party risk scoring for small businesses. List the vendors you depend on; VendorChain ranks which would hurt you most if compromised — **alone** and **through the trust chain** — and recommends remove / limit / watch.

Built as a SoK guided implementation: hexagonal Python core, FastAPI web UI, SQLite system of record seeded from a versioned JSON vendor-intel catalog.

## Features

- Accounts and businesses: sign up with or without a business, add more businesses later, member invites (`owner` / `analyst` / `viewer`), tenant isolation
- Per-vendor Access / Weakness / Damage scores (NIST SP 800-30 shaped, versioned `v1` model)
- Chain scoring: a vendor's risk rises with compromise it can inherit from vendors that reach it, and with what it can reach in turn (see [How scoring works](#how-scoring-works)); with no connections, chain risk equals standalone risk exactly
- Explainability: the strongest path from each vendor into your business, plus concentration flags
- Business criticality ("If customer info leaked, how bad would it be?") set at sign-up and editable later by the owner; saving re-runs the ranking
- CSV import of vendors and connections (`can_reach`), CSV export of vendors and rankings
- What-if scenarios ("Try a fix": reduce access, add controls, remove edges), kept separate from the real ranking
- Curated catalog (27 vendors) with breaches, certs, MFA posture
- Demo fixtures: restaurant SMB, Target 2013 HVAC replay (with and without hindsight)
- CLI evaluation harness for SoK tables
- Audit log of org/graph/assessment actions

## Quick start (laptop)

Needs Python 3.11+ (macOS: `brew install python@3.12`).

**One step:** creates `.venv`, installs, runs the tests, seeds the catalog and runs the evaluation.

```bash
cd vendorchain-public
./setup_and_run.sh
source .venv/bin/activate
vendorchain-web
```

**Or by hand:**

```bash
cd vendorchain-public
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# create schema + seed catalog from data/catalog/vendors_v1.json
vendorchain-seed

# run the web app (FastAPI + HTML/CSS UI)
vendorchain-web
# or: uvicorn vendorchain.adapters.web.app:app --reload --port 8000
```

Open http://localhost:8000. `vendorchain-web` does not auto-reload: after changing code, restart it and hard-refresh the browser (Cmd+Shift+R).

**Guided flow**
1. Landing → Get started
2. Create an account (add your business now, or tick "Skip for now" and use **+ Add a business** later)
3. Add vendors by hand or upload a CSV ([format below](#csv-format)), or open a sample from **Try an example**
4. Map who can reach whom → **Your ranking** → **Try a fix**

**Share with others (Docker + ngrok)**
```bash
docker compose up --build
# in another terminal:
ngrok http 8000
```
Send the ngrok HTTPS URL to teammates or graders.

### Tests

```bash
pytest -q
```

### SoK evaluation harness

```bash
vendorchain-eval
```

By default this scores `restaurant.json`, `target_2013.json` and `target_2013_preincident.json` into `data/eval_out/`. Pick fixtures or paths with `--fixture`, `--db` and `--out`:

```bash
vendorchain-eval --fixture target_2013_preincident.json --db sqlite:///data/eval.db --out data/eval_out
```

Writes CSV / Markdown / JSON comparing standalone vs chain ranks (and ground-truth top-k hits).

## CSV format

| Column | Required | Meaning |
|---|---|---|
| `name` | yes | Vendor name |
| `role_category` | yes | `payments`, `payroll`, `billing`, `email`, `website`, `cloud`, `it_support`, `hvac`, `security`, `other` |
| `access_level` | yes | `none`, `read`, `write`, `admin`, `remote_admin` |
| `data_classes` | no | `|`-separated: `public`, `internal`, `pii`, `financial`, `credentials`, `customer` |
| `catalog_slug` | no | Match to a catalog vendor (e.g. `toast`, `gusto`); blank = not in catalog (scored as unverified) |
| `can_reach` | no | `|`-separated vendor names this vendor can get into; blank or `Your business` = your business itself |
| `strength` | no | How strong that access is, 0–1 (default 0.7), one value per row |

```
name,role_category,access_level,data_classes,catalog_slug,can_reach,strength
Toast POS,payments,admin,financial|customer|pii,toast,Your business,1.0
Local IT MSP,it_support,remote_admin,credentials|internal,local-msp,Toast POS|Your business,0.85
Kaseya VSA,it_support,remote_admin,credentials|internal,kaseya,Local IT MSP,0.9
```

## How scoring works

Weights and constants live in `data/scoring_models/v1.yaml`.

**Standalone risk** is a weighted geometric mean of three factors (weights 0.35 / 0.35 / 0.30):
- **Access**: privilege level, role and data sensitivity, reduced by controls
- **Weakness (w)**: catalog breach history, certifications and MFA posture (unknown vendors are scored conservatively)
- **Damage (D)**: data sensitivity, the business's criticality, and boosts for customer data and remote/IT roles

**Chain risk** applies the same formula to chain-aware inputs. An edge `u → v` means a compromise of `u` can reach `v`.
- **Likelihood:** noisy-OR over inbound trust, `P_v = 1 − (1 − w_v) · Π_{u→v} (1 − P_u · strength · damping)`. On cycles, each vendor's inputs are computed with the vendor itself removed, so its own weakness can't echo back into it.
- **Reach:** `R_v = max(D_v, max_{v→w} strength · R_w)`; reaching your business is worth its criticality.
- **Chain risk** = `geometric_mean(access, max(w, P), max(D, R))`, never below standalone.

**Recommendations** (`domain/policies.py`): *remove* if chain ≥ 0.75 or standalone ≥ 0.70; *limit* if chain ≥ 0.45 or standalone ≥ 0.40; otherwise *watch*. Remote-admin vendors are at least *limit*. Control suggestions depend on access, role and inherited likelihood (`chain_influx`).

**Known limitations**
- The remove/limit thresholds don't scale with business criticality (only the scores do).
- Reaching your business is valued at its full criticality, on a different scale from a vendor's own damage; this is a modeling choice.
- Within cycles that don't include the vendor being scored, echoes are still counted once more than an exact computation would.
- Edge strengths are user estimates; results are only as good as the map of who can reach whom.

## Docker

```bash
export VENDORCHAIN_SECRET_KEY='replace-with-long-random'
docker compose up --build
```

SQLite lives in the `vc_data` volume. Swap to Postgres later by setting `VENDORCHAIN_DATABASE_URL=postgresql+psycopg://...` (same SQLAlchemy models).

## Architecture

```
adapters/web        →  application services  →  domain (scoring, chain, policy)
adapters/cli        →           ↓
                     infrastructure (SQLAlchemy repos, argon2, JSON seeder)
```

- **JSON** (`data/catalog/`) = curated public intel, seeded into SQLite
- **SQLite** = users, orgs, memberships, vendor graphs, assessment snapshots, audit
- Domain never imports the web framework or SQLAlchemy

## Security notes

- Passwords hashed with **argon2id**
- Sessions stored server-side; the browser keeps only the session token (HttpOnly cookie)
- Every use case checks org membership (fail closed); viewers cannot mutate; only owners change business settings
- User-supplied names (vendors, connections) are HTML-escaped before rendering
- Graph size limits (`max_vendors_per_org` 200, `max_edges_per_org` 500)
- Catalog/fixtures loaded only from the package `data/` directory
- Vendor graphs are sensitive business intel — no telemetry by default
- Set `VENDORCHAIN_SECRET_KEY` in any shared deployment

## Environment

| Variable | Purpose |
|---|---|
| `VENDORCHAIN_DATABASE_URL` | SQLAlchemy URL (default: `data/vendorchain.db`) |
| `VENDORCHAIN_SECRET_KEY` | App secret |
| `VENDORCHAIN_SESSION_HOURS` | Session lifetime (default 12) |

## Project layout

```
src/vendorchain/
  domain/           entities, scoring v1, chain propagator, policies
  application/      auth, org, vendor graph, assessment, what-if, CSV import, fixtures
  infrastructure/   SQLAlchemy, repos, seed (vendorchain-seed), container
  adapters/web/     FastAPI app, templates, static JS
  adapters/cli/     vendorchain-eval
data/catalog/       vendors_v1.json
data/fixtures/      restaurant.json, target_2013.json, target_2013_preincident.json
data/scoring_models/v1.yaml
tests/unit/         scoring and chain propagation
tests/integration/  auth/orgs, CSV import, assessment, sign-up, business settings
alembic/            migrations
setup_and_run.sh    one-step setup, tests, seed and evaluation
```

## Privacy

Assessment inputs (vendor relationships, access levels) can reveal how your business operates. Keep the SQLite file protected; do not commit `data/*.db`.

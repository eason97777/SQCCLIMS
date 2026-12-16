# SQCCLIMS

SQCCLIMS is a local **research LIMS** for semiconductor and materials labs. It combines sample tracking, process routes, measurement files, parsing and visualization on a single workstation using SQLite and local file storage.

[014 验收指南](docs/ACCEPTANCE.md) · [需求追踪矩阵](TRACEABILITY.md) · [自动化与审查](docs/VERIFICATION.md)

## Product and delivery

The product goal is to give research teams a shared workspace to organize, reuse and analyze data throughout wafer fabrication, process characterization and final chip testing. Teams can compare experimental runs as they progress and relate chip performance to actual Fab parameters and Inline or Offline observations. Current storage and analysis capabilities are described below. The [research workflow demo](docs/ACCEPTANCE.md) uses explicit sample, chip and evidence mappings with synthetic measurements. Laboratory acceptance is pending.

Start with [product goals](PRODUCT.md), the [product functional requirements](FRS.md), [current status](PROJECT_STATUS.md), [roadmap](ROADMAP.md), [data identity](docs/DATA_DICTIONARY.md) and the [analysis model](docs/ANALYSIS_MODEL.md).

### Delivery and ownership

Read the [management assessment](MANAGEMENT.md) and [active assignments](PROJECT_STATUS.md#active-work). The [verification guide](CONTRIBUTING.md#verification) and [Windows release checklist](packaging/installer/README_INSTALLER.md) describe separate local, integration and release checks. The headline project FRS is the v0.3.4 handoff text. The two-group analysis is illustrative and experimental planning is outside the present scope.

## Research workflows

The dashboard links to sample history, layout and characterization, measurements, Chip runs and reports. See [the walkthrough](docs/ACCEPTANCE.md) and [contract](specs/013-research-workflows/contracts/api.md). After building the frontend, create an isolated example with `python3 scripts/create_research_demo.py demo-data` in a fresh checkout. Use a new directory outside the repository for local work. Run the server with that same directory.

## Integration notes

See [the integration scope](specs/009-integrated-delivery/spec.md). Deploy UI and backend together through migration 023. Validate backup and restoration on an isolated copy before upgrading any working database. Review the [process record contract](specs/005-chip-joint-analysis/contracts/api.md) before using older clients. Reading a sample route does not advance it. Existing unbound records are not auto-linked.

## Start here

**New to the codebase?** Read in this order, then trace one request through the code:

1. This README — get it running (see [Quickstart](#quickstart)) and confirm health: `python3 tests/smoke_test.py`.
2. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — the mental model: 4 layers (HTTP → Features → Domain/Data → Infra) and the one-way dependency rule. **Most important doc.**
3. [`docs/Code_Structure.md`](docs/Code_Structure.md) — where everything lives.
4. [`docs/BACKEND_MODULES.md`](docs/BACKEND_MODULES.md) — per-module reference. Then **deep-read one feature**: `app/features/samples.py` alongside [`specs/001-samples/`](specs/001-samples/). One feature teaches all of them — they share the same shape.
5. [`docs/Data_Flow.md`](docs/Data_Flow.md) — how data moves + the deletion/data-safety policy (read before touching any delete path).
6. [`docs/GLOSSARY.md`](docs/GLOSSARY.md) — keep it open for the domain terms.

> **Best single move:** trace `GET /api/samples` through the layers — dispatched in `app/http/handler.py` → handled in `app/features/samples.py` → SQL via `app/db.py`. That 15-minute trace beats an hour of reading.

**Ready to make a change?**

- Rules you must follow: [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (the short, distilled version is in [`CLAUDE.md`](CLAUDE.md) / [`AGENTS.md`](AGENTS.md) at the repo root).
- How-to (add an endpoint, add a migration, git conventions): [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Every change** → follow the SDD flow: write `specs/NNN-slug/spec.md` (what/why) → `plan.md` (how, with the Constitution Check) → `tasks.md` → implement. Clone [`specs/001-samples/`](specs/001-samples/) as your example. See [`specs/README.md`](specs/README.md).
- **Small fix** → use the same SDD flow at the appropriate scope. Run the smoke test before and after. See [verification](CONTRIBUTING.md#verification).

`docs/` explains the system **as-built**; `specs/` is how new features get **specified**; the constitution governs both. If a doc ever disagrees with the code, trust the code and flag the doc.

## What it does

- **Sample tracking (LIMS)** — register samples, test data, characterization files, and performance datasets.
- **Process records** — capture per-sample, per-layer process records (substrate, resistance type, wafer thickness, free-form details).
- **MES process routes** — define route templates (project → layers → steps) and instantiate them per sample, advancing samples step by step with an event history.
- **Raw-data ingestion** — upload resistance and CD/SEM measurement files (CSV/XLSX) against raw-data records.
- **Parsing** — turn raw files into normalized, queryable parsed records (resistance maps, CD/SEM measurements).
- **Visualization** — generate **heatmaps** (resistance) and **violin plots** (CD/SEM) as downloadable chart artifacts.

## Tech stack

| Layer | Technology |
|-------|-----------|
| Backend | Python **standard library only** (`http.server` + `sqlite3`) — no third-party web framework |
| Database | SQLite (WAL mode), file-based, lives under the data directory |
| Frontend | **React 19 + TypeScript + Vite** single-page app |
| Parsers/visualizers | `parsers/` package (resistance + CD/SEM), invoked from the backend |

The backend is intentionally dependency-free so it can be packaged and run on a lab workstation with just a Python install. The `parsers/` visualizers depend on **matplotlib** (chart rendering) and **openpyxl** (XLSX) — the runtime third-party dependencies, declared in `requirements.txt`; **pyinstaller** is used only for Windows packaging.

## Repository layout

```
SQCCLIMS/                 # repo root
├── README.md               # this file
├── CLAUDE.md / AGENTS.md   # AI-agent entrypoint (identical twins): rules + workflow
├── CONTRIBUTING.md         # dev workflow (GitHub Flow), adding endpoints / migrations
├── CHANGELOG.md            # release history
├── server.py               # thin entrypoint
├── requirements.txt        # parsers/ runtime deps (matplotlib, openpyxl) + pyinstaller
├── app/                    # backend package (config, db, http, features, …)
├── parsers/                # resistance + CD/SEM parsers and visualizers
├── migrations/             # forward-only SQL migrations
├── frontend/               # React + TS + Vite SPA
├── .specify/               # SDD constitution + spec/plan/tasks templates
├── specs/                  # per-feature specs (spec/plan/tasks/contracts)
├── docs/                   # ARCHITECTURE, BACKEND_MODULES, Code_Structure, CODE_PRINCIPLES, Data_Flow, GLOSSARY
├── scripts/                # DB/file restore + maintenance CLIs
├── packaging/              # Windows service / installer build
├── templates/              # downloadable import templates
├── tools/                  # local dev utilities
└── tests/smoke_test.py     # regression smoke test
```

The tree above is a top-level overview; [`docs/Code_Structure.md`](docs/Code_Structure.md) is the full directory map.

## Quickstart

### Backend

Before starting the server or smoke test, activate a Python 3.11 virtual environment and install the `parsers/` runtime dependencies (matplotlib for charts, openpyxl for XLSX):

```bash
pip install -r requirements.txt
```

From the repo root:

```bash
python3 server.py --host 127.0.0.1 --port 8000
# optional explicit data directory:
python3 server.py --host 127.0.0.1 --port 8000 --data-dir ./data
```

On startup the server configures paths, ensures data directories, initializes the SQLite schema, runs pending migrations, and takes a startup backup before serving. It then serves the API under `/api/` and the built SPA for all other routes.

### Frontend

From `frontend/`:

```bash
npm install
npm run build      # outputs to frontend/dist, which the backend serves
# or, for live development:
npm run dev        # Vite dev server on :5173
```

The backend serves the production build from `frontend/dist`. For a fully working app, build the frontend before (or alongside) running the backend.

### Where data lives

All runtime state lives under the **data directory**:

- default: `data/`
- override with `--data-dir DIR` or the `LIMS_DATA_DIR` environment variable.

Subdirectories: `sample_testing.db` (the SQLite database), `uploads/`, `outputs/`, `logs/`, `backups/`. None of this is committed to git — only `.gitkeep` placeholders are.

### Smoke test

```bash
python3 tests/smoke_test.py        # from the repo root
```

Boots the server against a throwaway directory and checks API reads, sample writes, measurement attribution, analysis, deletion and concurrency. Exits non-zero on a detected regression. Keep it green.

## Configuration

| Env var | Meaning | Default |
|---------|---------|---------|
| `LIMS_HOST` | bind host | `0.0.0.0` |
| `PORT` | bind port | `8000` |
| `LIMS_DATA_DIR` | runtime data directory | `data` |
| `LIMS_ARCHIVE_DIR` | append-only upload archive directory (may live on a separate/larger disk) | `<data-dir>/archive` |
| `LIMS_AUTH_ENABLED` | turn token auth ON (truthy: `1`/`true`/`yes`) | off |
| `LIMS_AUTH_DISABLED` | hard-override that keeps auth OFF even if enabled | off |
| `LIMS_API_TOKENS` | token→role map, format `token:role,token:role` (roles: `viewer`/`operator`/`admin`) | empty |
| `LIMS_ENABLE_MOCK` | enable the test-only `POST /api/parsed-data/mock` endpoint (404 otherwise) | off |

Auth is **disabled by default**; see `docs/ARCHITECTURE.md` and `CONTRIBUTING.md` for details.

### Enabling auth

The frontend supports token auth. To turn it on:

1. Set `LIMS_AUTH_ENABLED=1` and `LIMS_API_TOKENS="<token>:admin,<token>:operator,<token>:viewer"`.
2. Restart the server and open the app — it shows a **login screen**. Each user
   pastes their access token; the frontend validates it via `GET /api/auth/me`,
   stores it (localStorage), and attaches it (`Authorization: Bearer`) to every
   request (including file downloads). A role badge + **Logout** appear in the top bar.
3. RBAC: `GET` needs `viewer`+, `POST/PUT/PATCH` need `operator`+, `DELETE` needs
   `admin`. An expired/invalid token returns the user to the login screen (401);
   an insufficient role surfaces a permission error (403).

When auth is OFF (default), no login is shown and no token is sent — behaviour is
unchanged. `LIMS_AUTH_DISABLED=1` hard-forces auth off even if enabled.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — layered architecture design (layer diagram, dependency direction, data model, infra).
- [`docs/BACKEND_MODULES.md`](docs/BACKEND_MODULES.md) — per-module backend reference (responsibility, key functions, endpoints).
- [`docs/Code_Structure.md`](docs/Code_Structure.md) — the full directory map.
- [`docs/CODE_PRINCIPLES.md`](docs/CODE_PRINCIPLES.md) — coding conventions for humans and coding agents.
- [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) — domain-model review: the storage-vs-transform axes, block boundaries, and naming collisions (advisory).
- [`docs/Data_Flow.md`](docs/Data_Flow.md) — data flow + the authoritative deletion & data-safety policy.
- [`docs/GLOSSARY.md`](docs/GLOSSARY.md) — plain-language definitions of domain and tech terms.
- [`docs/Development_Guide.md`](docs/Development_Guide.md) — redirect to [`CONTRIBUTING.md`](CONTRIBUTING.md) / this README.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — GitHub Flow (branch → PR → review → squash-merge), dev workflow, adding endpoints/migrations.
- [`migrations/README.md`](migrations/README.md) — migration mechanics.

### Spec-Driven Development (SDD)

`docs/` is the **as-built** technical reference; `specs/` is the forward-looking, per-feature **what/why/how** layer, governed by the project constitution.

- [`specs/README.md`](specs/README.md) — the SDD workflow (Spec → Plan → Tasks → Implement) and feature numbering.
- [`.specify/memory/constitution.md`](.specify/memory/constitution.md) — the project constitution: non-negotiable principles + governance.
- Worked exemplars under [`specs/`](specs/): [`001-samples/`](specs/001-samples/) and [`002-raw-data-parsing/`](specs/002-raw-data-parsing/).

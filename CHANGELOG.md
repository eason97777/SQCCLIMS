# Changelog

All notable changes to SQCCLIMS are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

- 014 makes sample-specific MES routes executable from the process library, including versioned methods, multiple Chip targets, draft protection, rework and time backfill. Adds reusable layouts, measurement links, report comparison and reviewed deletion dependencies. Ship frontend and backend together through migration 023. See the [acceptance guide](docs/ACCEPTANCE.md).

- Add versioned research history, sample-specific layouts, explicit evidence, reviewed Chip CSV imports and stage or Chip report snapshots. Include a [synthetic walkthrough](specs/013-research-workflows/acceptance.md).
- Upgrade client and backend together for migrations 010–014. Strong deletes check the reviewed impact digest. Measurement processing separates units. New performance uploads require a test type and characterization collections require a category.

- Add a [project handoff panel](specs/012-project-handoff/spec.md) to the dashboard. Filter samples across projects, review unlinked submissions and open existing measurements, characterization files and file archives. Keep the selected sample on entry and preserve UTF-8 filenames on authenticated downloads.

- Integrate the 004 artifact list and legacy performance redirects with the 008 architecture baseline.
- Bind submitted process records to actual MES sample steps. Roll out the UI and API together. Existing route clients must send sample_step_id for records and expected_sample_step_id for skip. No inferred historical links. Add oxidation entry and read-only route lookup.

- 007 aligns product requirements and task ownership, adds worktree and release checks and verifies the staged source package. A Windows version must be supplied at candidate build time.
- Analysis uses the newest successful parse for each identified source file and reports batch IDs. Independent uploads are preserved. Strong deletes now fail if backup or archive verification fails.

- 004 phases 0, 1 and 2a renamed analysis concepts, exposed manual and parsed data through measurements, and added the artifacts view.
- 006 documents product priorities and data ownership, adds review checks, and rejects ambiguous test-data attribution. CSV import reports actual inserted rows and errors.

## [1.0.0] - 2026-06-25

First consolidated release. The `restructure/layered-architecture` branch becomes
`main`: the codebase moves from a single-file server to a layered package with a
data-safety posture, optional auth, a Spec-Driven Development layer, and
concurrency-safe writes.

### Added
- **Layered backend** — `server.py` split into an `app/` package along clear
  layers (HTTP → features → domain/data → infra), one module per feature domain.
- **Structured logging** — per-request access log plus full stack traces on 500s.
- **Data safety** — SQLite WAL mode, startup database backups with retention, and
  append-only `deletion_audit` snapshots.
- **Optional auth + RBAC** — token-based viewer/operator/admin roles, disabled by
  default; login UI and `GET /api/auth/me`.
- **Upload archive** — append-only, content-addressed (SHA-256) storage of
  uploaded files.
- **Deletion policy** — cascade fixes, file cleanup, delete-preview endpoints,
  per-delete backup, and a delete-confirmation dialog in the UI.
- **Database restore CLI** — completes the backup/restore feature.
- **Spec-Driven Development layer** — `.specify/` (constitution v1.0.0 +
  spec/plan/tasks templates) and `specs/` with worked exemplars
  (`001-samples`, `002-raw-data-parsing`).
- **Root AI entrypoint** — `CLAUDE.md`/`AGENTS.md` with the project rules and the
  new-feature recipe.
- **Concurrent-writer safety** (spec `003`) — `PRAGMA busy_timeout`, a
  `db_session()` helper with deterministic connection close, race-safe
  `sample_uid` generation via `BEGIN IMMEDIATE` + bounded retry, a unique-index
  migration, and honest `409`/`503` error mapping. Concurrency covered by the
  smoke test.

### Changed
- Renamed the project SCRmonitor → **SQCCLIMS** and the env-var prefix
  `JIQT_` → `LIMS_`.
- De-nested the repository to a flat `SQCCLIMS` root.
- Consolidated documentation to one source of truth per topic; `docs/` is the
  as-built reference and `specs/` the per-feature SDD layer.
  `docs/Development_Guide.md` is now a redirect.

### Fixed
- Resolved gap-audit findings (P1–P4).
- Concurrent sample creates could silently mint duplicate `sample_uid`s; now
  prevented by a partial unique index plus in-feature retry.
- Stale SCRmonitor/JIQT references in the packaging docs.

# Contributing

How to work on SQCCLIMS. Read `docs/ARCHITECTURE.md` for the layer map and `docs/CODE_PRINCIPLES.md` for the conventions you must follow.

## Repository layout

The application lives directly at the repo root (`SQCCLIMS/`); the annotated directory tree is in [`docs/Code_Structure.md`](docs/Code_Structure.md). Unless noted otherwise, run backend commands from the repo root.

The `docs/` set: ARCHITECTURE (design), BACKEND_MODULES (module reference), Code_Structure (directory map), CODE_PRINCIPLES (coding conventions), Data_Flow (data flow + deletion/safety policy), GLOSSARY (terminology).

## Dev workflow (GitHub Flow)

We use **GitHub Flow**: `main` is always deployable and **protected** — all work lands via reviewed Pull Requests, never a direct commit to `main`.

All changes follow the Spec-Driven Development flow in [`specs/README.md`](specs/README.md) (constitution → spec → plan → tasks → implement): write the spec/plan/tasks before coding; the [constitution](.specify/memory/constitution.md) governs them all.

The loop:

1. **Branch off `main`** with a prefixed, descriptive name: `feat/<slug>`, `fix/<slug>`, or `chore/<slug>`. Keep branches short-lived.
2. **Capture a baseline:** `python3 tests/smoke_test.py` before you start.
3. **Make the change in the right layer** (thin HTTP handler; logic in features), in small **atomic commits** using Conventional Commits (`feat:`, `fix:`, `refactor:`, `chore:`, `docs:` — scopes welcome, e.g. `fix(parsing):`).
4. **Keep the smoke test green:** run it again after your change and add coverage for any endpoint you add or change.
5. If you touched the frontend, lint and build it: `cd frontend && npm ci && npm run lint:check && npm run build`.
6. **Human maintainers** open and approve the Pull Request against `main`. Agents stage only their scope, present the diff and proposed message, and wait for explicit confirmation before committing. Do not open or merge a PR as an agent unless explicitly asked. Don't commit runtime data, secrets, or build output (see Git conventions).

## Verification

Use Python 3.11 with requirements.txt installed in an activated environment. The current HTTP layer imports cgi. Use Node 24 and the frontend lockfile. Run the smoke test before any edit, then run the complete set after changes.

```sh
python3 tests/smoke_test.py
python3 scripts/work_status.py
python3 scripts/lead.py
python3 scripts/verify.py --install
```

For [parallel assignments](SUBAGENTS.md), run `python3 scripts/dispatch.py <tasks.md>` before dispatch and add `--audit <task> <worker-root>` before accepting each writer. Review the combined diff and retest in the lead checkout.

The [lead workflow](MANAGEMENT.md) uses `lead.py` to validate the handoff table, flag pending dependencies and show candidates. Verify actual merge commits and lab decisions separately. The worktree report reads local Git state against main, including uncommitted files. It does not merge anything. Resolve shared test, documentation or migration ownership before integration. Run the unified check without `--install` if the frontend dependencies already match the lockfile. It runs smoke, unittest discovery, frontend build, incremental lint, staged-source import and Git checks. The PR workflow separately runs `python3 scripts/verify.py --migration-base <base-commit-sha>` to reject modified historical migrations. Validate the appropriate business scenario in the merged tree. See [release evidence](packaging/installer/README_INSTALLER.md) before building a release candidate.

`npm run lint` still reports all violations. The incremental check compares error fingerprints to the reviewed baseline from main 4fac631. It fails on new errors, including replacements in another file. Remove obsolete entries when fixing debt. Never add exceptions just to turn a failing check green. Run the relevant business scenario from the spec in addition to these checks.

[Project status](PROJECT_STATUS.md) records ownership, dependencies and merge evidence. The new standalone tests check attribution, exact mixed-source statistics, migration numbering and existing rows during upgrades. The feature owner updates tasks, affected reference docs and the Unreleased log in the same PR. Confirm the actual merge revision at handoff. Keep each worktree scoped to its owner. Reviewers reconcile concurrent edits to migrations and shared tests before merge.

## When is a branch ready to push?

Push a branch only when it is **self-consistent, gates-green, and complete for its stated scope** — even if imperfect. Use the PR for *judgment* (design choices, trade-offs, "is this right?"), not to finish mechanical or half-done work: if a change is merely unfinished, finish it first; if it needs other eyes on a real decision, push and discuss in the PR. **One owner per branch**, and review comments are that owner's next task.

**Pre-push checklist:**

- [ ] Build / typecheck passes (frontend: `cd frontend && npm run build`).
- [ ] Smoke test green (`python3 tests/smoke_test.py`).
- [ ] No *new* lint errors (`npm run lint` — pre-existing errors excepted).
- [ ] Complete and consistent for the change's scope — no half-applied renames, no mixed old/new, no stray TODOs unless intentional.

## Pull requests & review

- A PR targets `main` and describes **what** changed and **why** (link the `specs/NNN-*` if there is one).
- A reviewer reads the diff and leaves **inline comments**, then **approves** or **requests changes**. Address every requested change with follow-up commits and re-request review.
- Once approved and green, the PR is **squash-merged** into `main` (one tidy commit per feature) and the branch is deleted.
- `main` is protected: no direct pushes, no force-pushes, no history rewrites.

## Adding a new endpoint

1. **Pick the right feature module** under `app/features/` (or, rarely, add a new one — one feature = one module). Implement the handler function there with input validation and **parameterized SQL** via `connect_db()`.
2. **Register the route** in `app/http/handler.py` → `handle_api()`: add a `method`/`path` branch that calls your feature function and returns `self.send_json(result[, status=...])`. Keep the handler thin — no business logic.
3. **Signal errors with exceptions**, not status codes: `ValueError` (400), `LookupError` (404), `ConflictError` (409), `AuthenticationError` (401), `AuthorizationError` (403). The handler maps them centrally.
4. **Add a migration** if the endpoint needs schema changes (see below).
5. **Extend `tests/smoke_test.py`** to exercise the new endpoint, and keep the whole suite green.

## Adding a DB migration

Migrations are **forward-only and checksum-guarded** (`app/migrations.py`; rules in `migrations/README.md`).

1. Create the **next-numbered** file: `migrations/NNN_short_description.sql` (monotonic numeric prefix, descriptive name — not `fix.sql`/`update.sql`).
2. Write plain SQL only (`CREATE TABLE`, `ALTER TABLE`, `CREATE INDEX`, `UPDATE` for backfills). **Do not** wrap statements in `BEGIN`/`COMMIT` — `run_migrations()` owns the transaction per file.
3. **Never edit or rename an applied migration.** Each file's SHA-256 is recorded in `schema_migrations`; if it changes after being applied, startup aborts. To change something, add a new migration.
4. Don't add new schema to `init_db()` — that holds the historical baseline only.
5. Apply by starting the server (`python3 server.py ...`); confirm the new version appears in `schema_migrations` and that restarting does not re-run it.

## Working on parsers

Parser source lives in `parsers/`. When changing parser behavior:

1. Keep parsing logic in the parser modules — don't embed it in UI code.
2. Keep generated charts, reports, and intermediate files in the runtime output directory.
3. Don't commit uploaded files or real experimental datasets used for manual testing.
4. Update the docs when adding a new supported file format or changing expected input templates.
5. Add or update `templates/` only with safe examples or required source templates.

## Enabling auth

Auth is off by default. See the auth section in [`README.md`](README.md) for the environment variables, roles, and how to turn it on.

## Git conventions

- **Branch, never commit to `main` directly.** Use `feat/*`, `fix/*`, `chore/*`; merge via PR.
- **Conventional Commits**, small and atomic: `feat:`, `fix:`, `refactor:`, `chore:`, `docs:`.
- **No history rewriting on shared branches** — avoid `push --force`, `reset --hard`, and rebasing already-pushed work unless coordinated.
- For the full "what not to commit" list (runtime data, databases, secrets, build artifacts), see [`docs/Data_Flow.md`](docs/Data_Flow.md).
- Before staging, sanity-check with `git status` / `git add -n .` that no secrets, data, database files, or build artifacts are included.
- Do not commit `.env` or any credentials.

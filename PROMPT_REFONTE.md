# MASTER PROMPT — Stabilize, fix and polish "Demande Dev"

> Paste this whole file into a coding agent that has the repository checked out and
> terminal access. Work through it top to bottom. Do not skip Phase 0.

---

## 0. Your role and mission

You are a senior full-stack engineer, QA lead and product designer working alone on a
real Flask application in this repository. Your mission is to make the application
**correct, coherent, secure, accessible and presentable**, without rewriting it from
scratch and without breaking what already works.

Priority order — do not invert it:

1. **P0 — Correctness**: the test suite must be green and the domain rules coherent.
2. **P0 — Security**: no privilege leaks, no leaked credentials, no debug artifacts.
3. **P1 — UX consistency**: each role sees only what it can act on, with clear copy.
4. **P1 — Design system**: one coherent visual language, light + dark, responsive.
5. **P2 — Hardening & performance**: queries, migrations, config, deployment.
6. **P3 — Documentation**: README, env template, decision log.

Do the whole job. Do not only report problems. Every defect listed below must be
either fixed or explicitly closed with a written justification.

---

## 1. What the product is

"Demande Dev" is an internal French-language application for managing software
development requests end to end:

- A **requester** (demandeur) describes a need, optionally with an AI assistant
  (local Ollama model) that asks clarifying questions and produces a structured
  summary of the need (`BesoinResume`). The requester confirms that summary.
- An AI-generated **specification document** (`CahierCharges`) is produced from the
  confirmed summary, section by section, versioned, editable, confirmable, and
  exportable to PDF.
- An **administrator** analyses, clarifies, approves or rejects the request.
- An approved request is converted into a **project** with a team of developers.
- Developers work on **tasks** (kanban: à faire / en cours / en revue / terminé),
  comment (with internal-only comments hidden from the requester), signal blockers,
  and upload **deliverables** (`Livrable` + versioned `LivrableVersion`).
- The administrator validates deliverables; the requester gives final acceptance.
- The administrator also manages users, roles, activation, password resets,
  application settings and audit logs.
- Notifications are in-app; an email service and backup service exist but are only
  exposed through CLI commands.

UI language is French by default with an English translation catalog
(`app/translations/en.json`) and a language switcher. All UI copy must stay French
by default. Code identifiers are French; keep that convention.

---

## 2. Stack and architecture map

- **Python 3.14 / Flask 3.1**, app factory in `app/__init__.py`, `run.py` entrypoint.
- **SQLAlchemy 2 style** via Flask-SQLAlchemy 3.1; models in `app/models.py`.
- **Flask-Login** sessions, **Flask-WTF** CSRF, **Flask-Limiter**, **Flask-Migrate**
  (Alembic migrations in `migrations/versions/`).
- **Jinja2 templates** in `app/templates/` (49 files), hand-written CSS in
  `app/static/css/` (4 files, ~9,190 lines), vanilla JS in `app/static/js/`.
- **WeasyPrint** for PDF export, **requests** to a local Ollama server for AI.
- Deployment: Dockerfile + docker-entrypoint (gunicorn), docker-compose,
  `deploy/` with Caddy/PostgreSQL production stack.
- Tests: `pytest` (29 files, 490 tests) using in-memory SQLite and the app factory.

Key blueprints: `auth`, `demandes`, `responsable`, `projets`, `taches`,
`livrables`, `notifications`, `cahier`, `assistant`, `recherche`, `main` (profile +
administration), `i18n`.

Domain status machines live in `app/models.py`:
`TRANSITIONS` (request), `TRANSITIONS_PROJET` (project), task status constants.

---

## 3. Measured baseline (verify this yourself first)

Run:

```bash
venv/bin/python -m pytest -q --tb=short
```

Expected baseline at the time this prompt was written:

- **1 collection error**: `tests/test_auth_ad.py:144` — `Role` has no attribute
  `DEVELOPER`.
- With that file ignored: **461 passed, 29 failed** (~3 minutes).

Also note:

- `git status` shows dozens of modified, uncommitted files: the tree is a
  half-merged refactor. Commit a baseline snapshot on a branch before changing
  anything.
- `migrations/versions/` has 3 revisions; the latest
  (`f7a1c2d3e4b5_identite_active_directory.py`) adds AD columns to `users` that the
  `User` model does not define. Schema and model are out of sync.
- `app/debug_login.py` contains a debug script that prints a password hash and
  password-check results. It is not registered as a route but must not ship.

Do not trust these numbers blindly; re-measure and record the exact output in
`BASELINE.md`.

---

## 4. Unified role model

The application has three roles:

- `DEMANDEUR` — creates and follows their own requests and projects.
- `DEVELOPPEUR` — works on assigned projects, tasks and deliverables.
- `ADMIN` — handles the complete business workflow (request decisions, project
  setup and status, teams, tasks and technical deliverable validation) and
  technical administration (users, settings and audit).

Existing `RESPONSABLE_IT` accounts must be preserved and migrated to `ADMIN`.
The original fusion revision is already in Alembic history as a no-op, so the
role-value conversion belongs in a new migration. Downgrade must not guess which
ADMIN accounts used to be business managers.

The role choices and permission tests should expose only these three roles.
Admins must be able to use both business and administration screens; requesters
and developers retain their scoped access.

---

## 5. Defect backlog (evidence + required fix)

### P0-1 — Active Directory authentication is half-integrated and broken

Evidence:

- `app/services/active_directory.py:313,320,563,594` uses `Role.DEVELOPER`, which
  does not exist (the constant is `Role.DEVELOPPEUR`). Any AD login hits
  `AttributeError`.
- `config.py` has **no** `AD_*` settings (server, base DN, groups, TLS, timeouts)
  and `.env.example` documents none.
- `User` in `app/models.py` has no `auth_source`, `ad_dn`, `ad_sam_account_name`,
  `ad_object_sid`, `ad_last_synced_at`, and no `AUTH_SOURCE_AD` /
  `set_unusable_password`, although migration `f7a1c2d3e4b5` adds those columns and
  `tests/test_auth_ad.py` expects them.
- `app/auth.py` contains no AD branch, no `get_active_directory_service`, no
  account provisioning/refresh, no conflict handling. Yet `test_auth_ad.py` is a
  complete specification for it (login page copy, disabled registration, role
  mapping, revalidation interval, account linking rules, 401/403 JSON behavior,
  cookie flags, session expiry).
- `ldap3` is **missing from `requirements.txt`**, so even the service cannot import
  in a clean install (it degrades silently).

Required fix:

- Add `ldap3` to `requirements.txt`.
- Fix all `Role.DEVELOPER` → `Role.DEVELOPPEUR` (application code and tests).
- Add the AD columns/properties to `User`, including `AUTH_SOURCE_LOCAL`,
  `AUTH_SOURCE_AD`, `set_unusable_password()`, and make `check_password` fail
  safely for AD accounts (stored hash must never be a real password).
- Add the AD config keys to `Config` and `.env.example`, all off/empty by default:
  `AD_AUTH_ENABLED=0`, `AD_SERVER`, `AD_PORT`, `AD_USE_SSL`, `AD_USE_STARTTLS`,
  `AD_BASE_DN`, `AD_DOMAIN`, `AD_ADMIN_GROUP_DN`, `AD_DEVELOPER_GROUP_DN`,
  `AD_BIND_DN`, `AD_BIND_PASSWORD`, `AD_USER_SEARCH_FILTER`,
  `AD_CONNECT_TIMEOUT`, `AD_RECEIVE_TIMEOUT`, `AD_TLS_VALIDATE`, `AD_CA_CERT_FILE`,
  `AD_GROUP_CONFLICT_POLICY`, `AD_REVALIDATE_INTERVAL`, `LOCAL_AUTH_ENABLED`.
- Wire AD login into `auth.login` exactly as the tests specify; keep local login
  working when AD is disabled.
- Never log passwords or bind credentials; map AD errors to generic user-facing
  messages (invalid credentials must not reveal whether the account exists).
- Hide the registration route/page when AD is enabled.
- Implement the periodic revalidation (role revocation, deleted/disabled account)
  with the configured interval, storing the check timestamp in the session.

Acceptance: `tests/test_auth_ad.py` and `tests/test_active_directory.py` pass;
`python -c "import app.services.active_directory"` works from a clean install.

### P0-2 — Task permissions are inverted

Evidence:

- `app/taches.py:64,102,151` restrict task creation, editing and deletion to
  `Role.DEVELOPPEUR`.
- `Tache.peut_changer_statut` (`app/models.py:836`) allows only the assigned
  developer; `Tache.peut_commenter` (`app/models.py:839`) allows developers and
  (incorrectly) admins.
- The tests expect the **administrator** to create/edit/assign tasks and change task
  status, while a developer may only change the status of their own assigned task
  and comment/block on it. This is why six notification tests and the end-to-end
  journey fail: the manager is rejected with 403 before any notification is sent.

Required fix:

- Admin can create/edit/delete tasks, assign/reassign
  developers, and change any task status in their project.
- Assigned developer can change status of their own task, comment, signal/resolve
  a blocker, upload deliverables. A developer must not be able to edit tasks they
  do not own, nor reassign them.
- Requesters and developers retain their scoped business permissions.
- Keep all checks server-side in addition to hiding buttons in templates.

Acceptance: `tests/test_notifications.py::TestDeclencheurs`,
`tests/test_commentaires.py`, `tests/test_parcours_complet.py` pass.

### P0-3 — Notifications and audit must stay consistent

Once P0-2 is fixed, verify and, if needed, complete:

- Assignment at creation and reassignment notify the new developer exactly once and
  never the previous one.
- Status changes notify the assignee and the project manager, never the actor
  (self-notification is already suppressed in `app/services/notifications.py`).
- Completing a task notifies the requester exactly once.
- Every notification linked to a project writes a `NOTIFICATION_CREEE` audit entry
  with the actor, and technical actions stay excluded from the project history
  (`AuditAction.ACTIONS_TECHNIQUES`).
- Use `selectinload`/joins to avoid N+1 when notifying a project team.

Acceptance: `tests/test_notifications.py` fully passes.

### P0-4 — Remove debug and dead artifacts

- Delete `app/debug_login.py` (prints password hashes; also `__pycache__` copies).
- Remove the stray `print()`-style debugging and the unused `app/static/js/auth.js`
  if nothing references it (verify first).
- Delete `__pycache__` directories from the working tree, keep them ignored.
- Ensure no password, token, bind credential or session value is ever logged.

### P1-1 — Requester experience contradicts its own tests

Evidence: `tests/test_demandes.py::TestRechercheEtFiltres` expects the requester UI
to be simplified but the current templates render the full IT filters.

Required:

- Requester request list: no "Toutes les priorités" advanced filter block; a single
  simple search/status control is enough.
- Requester sees requester vocabulary (`SOUMISE` → "Envoyée", etc. — the model
  already has `Status.DEMANDEUR_LABELS`), not internal workflow labels.
- New-request form: advanced options collapsed behind an "Options avancées" toggle
  (type/priority), essential fields visible first.
- Keep every form CSRF-protected and accessible.

Acceptance: the three failing `TestRechercheEtFiltres` tests pass and a requester
can complete the whole journey without seeing internal terminology.

### P1-2 — Admin dashboard shows the wrong information

Evidence: `tests/test_profile_admin_shell.py::test_tableaux_bord_admin_rendement`
expects KPI cards "Demandes à traiter", "À convertir en projet", "Projets sans
équipe", "Projets en cours", plus "Activité récente" and the role label
"Administrateur". The current admin dashboard does not render them.

Required: implement those KPIs in the admin dashboard template/context, computed in
SQL (no Python-side loops over all rows), and make sure the numbers reflect the
unified role model (admins see oversight metrics and business queues).

Acceptance: the test above and `tests/test_tableaux_bord.py` pass.

### P1-3 — Design system is fragmented

Evidence:

- 4 CSS files, ~9,190 lines: `style.css` (2,491), `requester.css` (2,844),
  `admin.css` (1,156), `aurora.css` (2,699).
- Three competing token systems: `style.css :root`, `aurora.css :root`
  (`--accent-primary`, glass surfaces), `requester.css .requester-body`
  (`--rq-primary`, hard-coded light values), `admin.css :root`.
- `base.html` loads `style.css` + either `requester.css` or `admin.css` + always
  `aurora.css`, and always sets `class="requester-body"` — even for admins. Dark
  theme tokens in `aurora.css` are then overridden by hard-coded light values in
  `requester.css`.
- Typography declares Inter / Sora / JetBrains Mono but no font is imported or
  self-hosted, so production falls back silently.
- Duplicated page families: `demandes/liste.html` vs `liste_demandeur.html`,
  `detail.html` vs `detail_demandeur.html`, same for projects/notifications.
- 11 inline `style="..."`, 30 hard-coded French strings outside the translation
  helper, 118 `<th>` without `scope`, and demo copy ("Version démo v0.2",
  "Interface de démonstration") visible in a production deployment.

Required:

1. Establish **one token layer** (colors, spacing, radius, typography, shadows,
   z-index) in a single place. `aurora.css` is the best candidate; move the
   requester/admin palettes onto those tokens and delete the duplicates.
2. Guarantee the dark theme works on every page. Remove hard-coded light colors
   from `requester.css`/`admin.css`; use tokens. Verify contrast ≥ 4.5:1 for body
   text and ≥ 3:1 for large text/UI borders.
3. Self-host or explicitly fall back for fonts (no silent network dependency).
4. Reduce CSS to at most: tokens/base, layout/components, role-specific overrides.
   Do not leave 9k lines of conflicting rules. Remove dead selectors.
5. Replace the duplicated `*_demandeur.html` templates with one template using
   role-based blocks/macros where practical; keep the requester variant genuinely
   simpler.
6. Remove demo copy from user-facing pages; show the configured organization
   instead.
7. Keep the existing visual identity (blue/violet aurora, glassy cards) — this is
   a refactor, not a redesign.
8. Add `scope="col"` to table headers, visible `:focus-visible` styles, and
   respect `prefers-reduced-motion` for the aurora animations.

Acceptance: every page renders correctly at 360 / 768 / 1440 px, in light and dark
theme, with keyboard-only navigation; no horizontal scroll; no hard-coded palette
outside the token layer; `test_accessibilite.py` and `test_profile_admin_shell.py`
pass.

### P2-1 — Migrations are not the single source of truth

Evidence: `app/__init__.py` calls `db.create_all()` in development and also runs
raw `ALTER TABLE` / `CREATE INDEX` helpers from `app/models.py`
(`migrer_username`, `migrer_utilisateurs`, `creer_index_recherche`) on every app
start. This duplicates Alembic, hides drift, and is unsafe in production.

Required:

- Make Alembic authoritative. Remove runtime `ALTER TABLE` helpers and
  `create_all()` from the factory (keep an explicit test-only path if needed).
- Generate a clean migration matching the final models, including the AD columns
  and any model changes you make.
- Verify `flask --app run.py db upgrade` on a fresh SQLite DB and on PostgreSQL.
- Keep `AUTO_CREATE_SCHEMA` out of production config.

### P2-2 — Security and configuration hardening

- `config.py` falls back to a public dev `SECRET_KEY`. Keep the dev fallback only
  in `DevelopmentConfig`; `Config`/production must fail closed (the factory already
  validates production — extend it to refuse the dev key in any non-dev env).
- `SESSION_COOKIE_SECURE` must be on for production (already validated) and off
  only for local HTTP.
- SMTP: enforce STARTTLS when credentials are configured and never send
  credentials over plaintext; do not silently accept `SMTP_USE_TLS=0` with a user.
- Rate limiting: document that `memory://` is per-process; recommend Redis for
  multi-worker deployments in the README.
- The `/health` endpoint exposes `environment` and the migration revision. Keep
  `status`/`database` for the healthcheck and restrict details to non-production
  or to loopback; a missing writable deliverables directory should make the health
  check fail in production.
- Add a CSRF error handler (400 with the app's error page) instead of silently
  redirecting; verify it does not leak the token.
- Validate uploaded deliverables: allowed extensions/MIME, size from settings,
  randomized stored filename (already partially done — audit it), no path
  traversal on download, `Content-Disposition: attachment`.
- Add `Content-Security-Policy` compatible with the inline bootstrap theme script
  (move it to a file or use a nonce) and keep HSTS/`nosniff`/frame policy.

### P2-3 — Performance and correctness of queries

- The global context processor (`app/__init__.py`) calls `obtenir_parametres()` and
  `Notification.non_lues_pour()` on **every** request. Cache settings per request
  (or in `g`) and use a single aggregate query for the unread count.
- `ChatConversation.prompt_messages` slices `self.messages[-20:]`, loading the
  entire history into memory. Query the last N messages with `ORDER BY id DESC`
  then reverse them.
- Audit list/detail templates and dashboard services for N+1 queries; add
  `selectinload` for relationships actually rendered (team, tasks, deliverables,
  versions, authors).
- Add pagination to any list that can grow unbounded; clamp page numbers.
- Confirm `set_reference()` is always called after `flush()` and that references
  stay unique under concurrency (unique constraint + retry or sequence).

### P2-4 — Remove dead/unused integrations

- `app/services/email.py` is only used by CLI. Either wire optional email
  notifications behind a config flag (`NOTIFICATIONS_EMAIL_ENABLED=0`) or remove
  the dead path and document that notifications are in-app only. Do not add
  network calls to the request path without a flag and timeout.
- Same for backup: keep it CLI-only and document the restore procedure.

### P3-1 — Documentation and developer experience

- Add a root `README.md`: purpose, roles, screenshots-free architecture diagram,
  local setup (venv, `.env`, Ollama optional), test command, Docker, production
  notes, backup/restore.
- Complete `.env.example` (AD, SMTP/TLS, session, proxy, rate-limit storage).
- Add a minimal lint/format configuration (ruff) and run it; do not introduce
  behavior changes through formatting.
- Add CI (GitHub Actions) running `pytest` on push, with a service-free SQLite job.
- Add `CONTRIBUTING`-style notes only if the repo already has contributors; do not
  invent process.

### P3-2 — Deployment coherence

- `docker-compose.yml` uses `network_mode: host` while the production compose uses
  a bridge network. Pick one; document the choice. `network_mode: host` disables
  port mapping and weakens isolation.
- `TLS_ENABLED` defaults to `0` in compose but `1` in the entrypoint. Align them
  and make the healthcheck use the same scheme logic.
- Gunicorn runs 1 worker × 4 threads; AI calls can take up to 15 minutes
  (`OLLAMA_CAHIER_TIMEOUT=900`). Document the implication and ensure the reverse
  proxy timeout (Caddy) is longer than the gunicorn timeout.
- Verify the container runs as non-root (it does), that volumes are writable by
  uid 1000, and that `flask db upgrade` is safe to run on every start.

---

## 6. Execution order (do not parallelize blindly)

**Phase 0 — Baseline**
- Create a branch. Commit the current tree as-is (or stash) so every later change
  is reviewable.
- Run the suite, record exact failures in `BASELINE.md`.
- Run the app locally (`./start-app.sh`) and log in as each role.

**Phase 1 — Role model & permissions**
- Write `DECISIONS.md`.
- Fix the migration conflict, centralize permissions, correct task/project/
  deliverable rights.
- Re-run the permission and journey tests until green.

**Phase 2 — Active Directory**
- Implement everything in P0-1.
- Run AD tests plus the existing security tests.
- Verify local login still works with AD disabled.

**Phase 3 — Notifications & audit**
- Complete P0-3, re-run notification and history tests.

**Phase 4 — Requester UX & admin dashboard**
- Implement P1-1 and P1-2, re-run their tests.

**Phase 5 — Design system**
- Refactor CSS/templates per P1-3, then manually verify every page in both themes
  and three widths. Keep the existing identity.

**Phase 6 — Hardening, performance, docs, deployment**
- P2 and P3 items, then the full definition of done.

Commit after each phase with a message explaining **why**, and keep unrelated
changes out of the same commit.

---

## 7. Guardrails

- **Never** delete, skip, xfail or weaken a test to obtain a green suite. If a test
  is genuinely obsolete, prove it with the intended behavior, update the test and
  document the change in `DECISIONS.md`.
- **Never** add lint/type suppressions, broad `except Exception: pass`, or silent
  fallbacks to hide a failure.
- **Never** log or commit secrets, password hashes, AD bind passwords or session
  contents. Do not read `.env`; use `.env.example`.
- Keep all authorization checks **server-side**; template hiding is cosmetic only.
- Every mutating route keeps CSRF protection and a POST method.
- Preserve French UI copy and the i18n mechanism; add new strings to
  `app/translations/en.json`.
- No new dependency unless it is required by an explicit item above (`ldap3` is).
- Keep diffs scoped; do not reformat whole files opportunistically.
- Do not change production data or deploy; this is a local code task.

---

## 8. Definition of done

Run and report the exact output of each:

```bash
venv/bin/python -m pytest -q                     # 0 failed, 0 errors
venv/bin/python -m compileall -q app             # clean
flask --app run.py db upgrade                    # on a fresh empty SQLite DB
flask --app run.py db upgrade                    # on a fresh PostgreSQL DB
./start-app.sh                                   # app starts, /health returns 200
```

Manual matrix (must be verified, not assumed):

| Route / action | DEMANDEUR | DEVELOPPEUR | ADMIN |
|---|---|---|---|
| `/` dashboard | own | own | oversight + KPIs |
| `/demandes` | own only | 403 | all |
| `/responsable` | 403 | 403 | 200 |
| approve / reject request | 403 | 403 | 200 |
| create project | 403 | 403 | 200 |
| create/edit task | 403 | assigned tasks only | 200 |
| validate deliverable | 403 | 403 | 200 |
| `/administration/*` | 403 | 403 | 200 |

Additional checks:

- Login with AD disabled, then enabled with a fake service: both paths work;
  invalid credentials never reveal account existence.
- Requester completes: create → assistant/resume → confirm → submit → follow
  status → read project → accept delivery, without seeing internal labels.
- Dark theme: no white flashes, no unreadable text, on every page.
- 360 px width: sidebar opens/closes, no horizontal scroll, forms usable.
- Keyboard only: skip link, focus visible, dropdowns and dialogs close with Esc.
- No `print()` of sensitive data, no `debug_login.py`, no demo copy in production.
- `README.md` lets a new developer run the app in under 10 minutes.
- `git diff` contains only intentional changes; each phase committed separately.

---

## 9. Reporting format

For each phase, respond with:

1. **Root cause** (one or two sentences).
2. **Files changed** (paths).
3. **Behavior change** (before → after), including the role matrix impact.
4. **Verification** (exact command and result; if a check could not run, say so
   plainly and why).
5. **Remaining risk / follow-up** (only real ones).

Do not claim a test passes unless you ran it. Do not claim the design is fixed
unless you inspected each page in both themes and three widths.

---

## 10. Quick landmarks

| Concern | Path |
|---|---|
| App factory, security headers, context processor | `app/__init__.py` |
| Config, env defaults, production validation | `config.py`, `.env.example` |
| Roles, status machines, domain model | `app/models.py` |
| Permission helper | `app/permissions.py` |
| Login (local + to-be AD) | `app/auth.py` |
| AD service | `app/services/active_directory.py` |
| Request workflow | `app/demandes.py`, `app/responsable.py` |
| Projects, team, status | `app/projets.py` |
| Tasks, comments, blockers | `app/taches.py` |
| Deliverables, versions, validation | `app/livrables.py` |
| Notifications + audit | `app/services/notifications.py`, `app/models.py` |
| AI summary + specification | `app/assistant.py`, `app/cahier.py`, `app/services/ollama.py` |
| Search/dashboards | `app/services/recherche.py`, `app/services/tableau_bord.py` |
| Admin | `app/routes.py` |
| Templates | `app/templates/` |
| Design system | `app/static/css/` |
| Migrations | `migrations/versions/` |
| Tests | `tests/` |
| Deployment | `Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, `deploy/` |

---

**Begin with Phase 0. Do not ask for confirmation; make the decisions above,
justify them in `DECISIONS.md`, and show measured results.**

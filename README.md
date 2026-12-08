# Course.hub

**Discover. Learn. Build Your Career.**

Course.hub is a learning and course discovery platform with 18 demonstration
courses across six categories. Course descriptions and INR prices are
illustrative.

## Architecture

```mermaid
flowchart LR
    Visitor["Visitor or administrator"] --> Streamlit["Streamlit app.py"]
    Streamlit --> Pages["Pages and UI components"]
    Pages --> Services["Course, lead, AI, and admin services"]
    Services --> LocalDB[("Local SQLite: courses, leads, activity")]
    Services --> Turso[("Turso Cloud: persistent courses, leads, activity")]
    Seed["database/seed_courses.py"] --> LocalDB
    Seed --> Turso
    Services --> LangChain["LangChain Gemini integration"]
    LangChain --> Gemini["Google Gemini API"]
```

## Streamlit interface

Use Python 3.12. From the project folder in VS Code PowerShell, run:

```powershell
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the localhost URL printed by Streamlit, usually
`http://127.0.0.1:8501`. Use the top navigation to move between pages and
the Course.hub chat button to open the assistant. Use the homepage course
section to search by skill or filter by category.

- **Home** offers course search, featured courses, categories, and roadmap navigation.
- **Explore Courses** supports title and skill search, category and difficulty
  filters, maximum price and duration, sorting, detail pages, and comparison
  of up to three database records.
- **Course.hub** opens from the floating chat button and helps visitors find courses,
  compare options, and navigate to details, enquiries, or the roadmap. Gemini
  extracts intent and filters, then selects from eligible SQLite course IDs.
  The widget validates IDs and renders course facts directly from the database.
  Calendar-duration requests can return related courses with study-hour estimates.
- **AI Learning Roadmap** collects a learning profile and asks Gemini for a
  structured plan. The app validates the milestones, week ranges, and course
  IDs before rendering exercises, projects, outcomes, and course links.
- **Course Enquiry** accepts optional enquiries with explicit consent and can
  preselect a course from the explorer or roadmap. Submission returns a lead ID.
- **Admin Dashboard** is available at `/admin` and requires credentials created with
  `.\.venv\Scripts\python.exe setup_admin.py`. Choose a username and enter a
  new password of 8 to 1,024 characters twice. Restart Streamlit after setup
  and use those credentials on the dashboard. The dashboard shows lead
  totals, analytics by course, category and priority, search and filters,
  and activity history. Metrics, lead rows, and activity logs refresh every
  10 seconds while the dashboard is open. **Refresh now** reloads the data on
  demand. To edit a lead, enter its ID from the table. Counts reflect
  enquiries. Status changes record a `LEAD_STATUS_UPDATED` event.

Set `GOOGLE_API_KEY` and `GEMINI_MODEL=gemini-3.5-flash-lite` in your ignored
local `.env` for the verified model. For persistent hosted lead and activity
storage, also set both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`; when both
are present, all database operations use Turso and a connection failure is
reported as a storage error without falling back to temporary SQLite. When
neither is present, the app keeps using local SQLite at
`data/business_assistant.db` (or `LEADS_DB_PATH`). Streamlit Community Cloud
secrets with these top-level names are exposed to the application as
environment variables. Do not place either value in source files or commit
local secret files. The app shares one request budget across
chat and roadmap generation. Neither workflow requires contact details.

The app binds to localhost. Chat limits are five requests per browser session
and twelve per server process per rolling minute. Sessions, lockout state, and
request limits reset on restart. An admin session is checked on reruns and
protected operations. An idle browser can retain data it already rendered
until its next interaction. SQLite is unencrypted at rest. Gemini receives
chat questions, their recent context, and the learning profile when a roadmap
is generated. Keep personal details out of those fields. Lead submission and
scoring run locally. Model-written educational advice can be inaccurate.
Use synthetic data for demos and review these limits before public deployment.

If Windows blocks Streamlit's chart libraries, the dashboard renders count bars
and tables using lighter Streamlit components.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` and `pages/` | Streamlit entry point and application sections |
| `ui/` | Layout, course catalogue components, and the floating Course.hub widget |
| `services/` and `prompts/` | Gemini and LangChain integration, course and roadmap logic, leads, and administrator authentication |
| `database/` | Local SQLite, Turso selection and compatibility adapter, schema, and demo course seeding |
| `utils/` | Shared input validation |
| `tests/` | Automated service, adapter, Streamlit, and optional live Turso tests |
| `Dockerfile` and `compose.yaml` | Linux container build and local persistent storage |
| `docs/` | [Terminal tools and backend reference](docs/terminal-and-backend.md) |

Local environment files, SQLite records, verification screenshots, and Python
caches are excluded from version control. Use `.env.example` as the configuration
template.

## Deployment prerequisites

Use Python 3.12 and upgrade pip in the build environment before installing
dependencies. Configure `GOOGLE_API_KEY`, the administrator variables and
both Turso variables using the host's secret manager or injected environment
variables. Streamlit Community Cloud uses Turso when both database secrets are
present; do not rely on its local filesystem for persistent records. Local
development and Docker continue to use SQLite when Turso is not configured.
Local SQLite files are unencrypted by default.

For an approved deployment, set the server bind address and port with
`--server.address` and `--server.port` as required by the host. Terminate HTTPS
at the reverse proxy or load balancer, restrict origins to the site, and keep
Streamlit's XSRF protection enabled. The local configuration explicitly
disables static-file serving and browser exception details.

## Persistent database configuration

Local development and Docker use the existing SQLite database when neither
`TURSO_DATABASE_URL` nor `TURSO_AUTH_TOKEN` is set. Configure both variables
to use the existing Turso Cloud database for courses, leads, and activity
logs. Supplying only one is an error. If Turso is unavailable, storage
operations fail safely; the application does not switch to temporary SQLite.
The `libsql-py` adapter preserves the application's sqlite-style row access,
named parameter bindings, and transactions. Initialization and seeding are
idempotent and preserve database rows.

Add both variables as top-level Streamlit Community Cloud secrets, or to the
ignored local `.env` file for local use. Compose passes them through from
`.env`; leave both empty to retain the local SQLite volume. Do not commit
database credentials or `.streamlit/secrets.toml`. Remote search retains the
existing casefold matching by filtering returned records in Python, since the
remote driver does not support SQLite custom SQL functions.

## Enquiry confirmation email

After a new enquiry and its creation/scoring activity rows commit, the app sends
the learner a confirmation through Gmail SMTP using STARTTLS. Configure
`SMTP_USERNAME` as a Gmail address you control and
`SMTP_APP_PASSWORD` as a Gmail App Password in the ignored local `.env` file or
as top-level Streamlit Community Cloud Secrets. Never use a normal Gmail account
password or add the app password to source control. The included `.env.example`
contains placeholders only. Set `NIXIA_PUBLIC_URL` to your hosted app URL
to include its link in confirmation emails.

Email delivery failures do not roll back or hide a saved enquiry. Successful
and failed send attempts are recorded in `activity_logs` without contact details.
An exact duplicate submission is rejected before email delivery. SMTP uses a
10-second timeout, a process-local limit of 20 attempts per minute, and a
five-minute cooldown per recipient. Tests mock SMTP and never send real email.

Run a single instance for a supervised demonstration. Login lockout, admin
sessions, and AI request budgets are process-local and reset with a restart.
Enforce a provider quota and a public traffic limit before exposing chat to
unrestricted traffic. Confirm rotation of any previously exposed credential.
The AI provider boundary removes recognizable email addresses and phone
numbers. Keep sensitive information out of chats and learning profiles,
since pattern-based filtering can miss unusual formats.

Install the test dependency with
`.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`, then
run `.\.venv\Scripts\python.exe -m pytest -q`.
Streamlit AppTest uses mocked Gemini replies, synthetic administrator
credentials, and temporary databases.

## Run with Docker

Start Docker Desktop in Linux containers mode on Windows, or use Docker Engine
with the Compose v2 plugin on Linux. Run the following from the project root in
PowerShell:

```powershell
docker version
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8512/_stcore/health
```

Open `http://127.0.0.1:8512`. Set `NIXIA_HOST_PORT` to choose a different host
port. Compose binds the host port to loopback. The image listens on port 8501
by default and supports a hosting platform's `PORT` or
`STREAMLIT_SERVER_PORT` when run outside this fixed Compose mapping. Its health
check uses the same port and the Streamlit health endpoint.

Compose reads the local ignored `.env` and passes only the explicitly listed
Gemini, administrator and Turso settings. Use `.env.example` for placeholders when
setting up a fresh workspace. Existing administrator settings can be reused
locally. For a fresh setup, run `setup_admin.py` on the host using the local
Python environment, then run `docker compose up -d --force-recreate nixia`
to pick up the settings. Keep credential values private and use
`docker compose config --quiet` when validating Compose with real credentials.
Anyone with Docker daemon access can inspect a running container's environment.

The production image runs as UID and GID 10001. Compose mounts the named
`nixia-data` volume at `/app/data`, uses
`LEADS_DB_PATH=/app/data/business_assistant.db`, and initializes the schema
and all 18 demo courses at startup. A fresh Docker-managed volume inherits
the image directory ownership. For a host-mounted disk, give UID 10001 write
access to the directory. The local Windows database and its contents stay
outside the image and volume. Container restarts, recreation, and
`docker compose down` preserve the named volume. Avoid `down --volumes` for a
volume containing records you need.

### Linux tests and verification

```powershell
docker build --target test -t nixia:test .
docker run --rm --network none nixia:test
docker image inspect nixia:local --format '{{.Size}}'
$nixiaContainer = docker compose ps -q nixia
docker stats --no-stream $nixiaContainer
docker scout cves nixia:local
```

The test stage includes pytest and fixtures. The production stage inherits
the runtime without the test stage.

For browser persistence checks, use a separate Compose project such as
`docker compose -p nixia-verification up --build -d --wait` on a different
loopback port. Submit a synthetic lead through the browser, then verify its ID
and activity as an authenticated administrator. Repeat after
`docker compose -p nixia-verification restart nixia` and again after
`docker compose -p nixia-verification up -d --force-recreate --wait`.

### SQLite backup and recovery

Store backups in a private location. Use SQLite's backup API to capture a
consistent snapshot while the application runs:

```powershell
docker compose exec -T nixia python -c "import os, sqlite3; src = sqlite3.connect(os.environ['LEADS_DB_PATH']); dst = sqlite3.connect('/tmp/nixia-backup.db'); src.backup(dst); dst.close(); src.close()"
$nixiaBackup = Join-Path $env:TEMP ("nixia-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".db")
docker compose cp nixia:/tmp/nixia-backup.db $nixiaBackup
docker compose exec -T nixia python -c "from pathlib import Path; Path('/tmp/nixia-backup.db').unlink(missing_ok=True)"
```

Move the snapshot from temporary storage to your protected backup location.
Test recovery in a fresh Compose project with a separate volume. For an
existing snapshot at `$nixiaBackup`, the following checks its integrity and
refuses to replace an existing database:

```powershell
docker compose -p nixia-recovery run --rm --no-deps -T -v "${nixiaBackup}:/backup.db:ro" nixia python -c "import os, sqlite3; from pathlib import Path; src = sqlite3.connect('file:/backup.db?mode=ro', uri=True); sys = __import__('sys'); result = src.execute('PRAGMA quick_check').fetchall(); target = Path(os.environ['LEADS_DB_PATH']); sys.exit('Backup failed integrity check or recovery database already exists') if result != [('ok',)] or target.exists() else None; dst = sqlite3.connect(target); src.backup(dst); dst.close(); src.close()"
```

Start the recovery project on a different loopback port, then verify the
restored leads and activity as an authorized administrator before any cutover.

### Public release gate

**Deployment status** — The application runs locally. A public URL will be
recorded here after independent verification.

Confirm that the previously exposed Gemini key was revoked and put the
replacement into managed runtime secrets before public deployment. Use one
instance with a private persistent disk, a TLS proxy that supports Streamlit
WebSocket upgrades, backed-up SQLite storage, and request limits at the public
edge. Confirm Gemini egress and quota protection from the selected host.

The runtime needs `GOOGLE_API_KEY`, `GEMINI_MODEL`, `ADMIN_USERNAME`,
`ADMIN_PASSWORD_HASH`, and `ADMIN_PASSWORD_SALT`. Set `LEADS_DB_PATH`
to a new database on the private persistent disk. For Docker, mount the disk
at `/app/data`, allow UID 10001 to write there, and use
`/app/data/business_assistant.db`. Startup initializes the schema and seeds
the demonstration catalogue. Use a clean database for public demos and
keep the local `.env` and development database private.

For a free Streamlit Community Cloud demo, select the GitHub repository,
`main`, `app.py`, and Python 3.12. Enter Gemini and administrator settings
as top-level values in Streamlit Secrets and set
`NIXIA_TEMPORARY_STORAGE = "1"`. Leave `LEADS_DB_PATH` unset so the app
initializes a fresh local SQLite database. Use synthetic enquiries only.
Hosted SQLite records may be lost during restarts or redeployments.

Render's free web service lacks persistent disks.
Paid Render is an option with billing approval and a permitted source for the
image. An existing Linux VM with persistent storage can run the verified
Docker image without a GitHub push, with HTTPS and WebSocket upgrades handled
at the reverse proxy.

After the host is configured, verify the public URL from a signed-out browser.
Check the catalogue, live Gemini course and roadmap requests, and a synthetic
enquiry through scoring, admin status updates, and a host restart. Check desktop
and mobile layouts and confirm that private dashboard data stays behind login.

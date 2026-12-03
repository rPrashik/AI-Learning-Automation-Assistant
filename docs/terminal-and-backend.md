# Terminal tools and backend reference

## AI Business Teacher terminal

A terminal chatbot for learning business and technology topics. It uses LangChain's Gemini integration and defaults to `gemini-3.5-flash-lite`.

## Run locally

Use Python 3.12 and open PowerShell in the project root. If you are setting up a fresh workspace, create the virtual environment with `python -m venv .venv`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `GOOGLE_API_KEY` in `.env` using a Gemini Developer API key. `GEMINI_MODEL` is optional and defaults to `gemini-3.5-flash-lite`. Shell environment variables take precedence.

```powershell
.\.venv\Scripts\python.exe main.py
```

Ask a question or follow up on a prior answer. Use `/clear` to reset history or `/exit` to quit. The terminal sends the latest question and up to five previous exchanges to Gemini. History lives in memory while the program runs. Avoid entering sensitive information. The system prompt guides the model's behavior, and its answers can still be incorrect or influenced by untrusted prompts.

## Optional lead capture

From the project folder, launch the separate submission flow:

```powershell
.\.venv\Scripts\python.exe lead_cli.py
```

For a synthetic demo, enter `Ananya Demo`, `ananya.demo@example.com`, a blank
phone, `Marketing`, and `I would like to learn about customer segmentation.`
Type `yes` to consent to storage. The CLI displays the new lead ID. The chatbot
continues to launch with `main.py` and asks for no personal details.

| Input | Validation |
| --- | --- |
| Full name | 2–100 characters, with Unicode letters and marks, spaces, hyphens, and apostrophes |
| Email | Required, basic address format, maximum 254 characters, trimmed and lowercased |
| Phone | Optional, 7–15 digits if supplied, with an optional leading country-code plus sign |
| Area of interest | Required, maximum 100 characters |
| Enquiry | Optional, maximum 1,000 characters |
| Consent | Explicit agreement required |

## SQLite lead storage

The database initializes on first use at `data/business_assistant.db`. Set
`LEADS_DB_PATH` in `.env` to use a different `.db` file. Tests pass temporary paths
directly. SQLite stores the following fields in `leads`.

| Columns | Storage |
| --- | --- |
| `id` | Autoincrementing integer primary key |
| `full_name`, `email`, `area_of_interest` | Required text |
| `phone`, `enquiry` | Nullable text |
| `consent` | Required integer constrained to 1 |
| `status` | Required text, defaults to `New`, also accepts `Contacted` and `Closed` |
| `created_at` | Required UTC ISO 8601 timestamp |
| `course_id` | Optional foreign key to `courses.id` |
| `experience_level`, `enrollment_intent`, `preferred_timeline` | Learning profile and enquiry intent |
| `lead_score`, `lead_priority` | Score from 0 to 100 and High, Medium, or Low priority |

The `courses` table contains title, category, description, difficulty, hours,
illustrative INR price, prerequisites, outcomes, syllabus, skills, active
status, and creation time. The database seeds each demo title once. The
migration adds nullable lead columns and updates the activity table inside
one transaction, retaining existing lead and activity IDs. Historical leads
may have no course or score. Back up existing SQLite data before starting an
upgraded instance.

Lead scoring uses intent (50/30/15/5), timeline (30/20/10/0), and 20 points
for selecting a specific course. High is 70–100, Medium is 40–69, and Low is
0–39. The lead write and its `LEAD_CREATED` and `LEAD_SCORED` events commit
together. An identical repeat produces no new records.

Identical normalized submissions are rejected within five minutes by default.
Internal callers can set `duplicate_window_seconds` when submitting. Duplicate
detection and insertion use one transaction. Queries bind values as parameters,
failed writes roll back, and connections close after each operation. Internal
retrieval supports ID lookup, paginated listing, and counts.

Lead data is used only for local storage. SQLite files and sidecars are ignored
by Git. SQLite does not encrypt data at rest by default. The lead CLI only
submits enquiries and shows their IDs. Administration uses the separate
authenticated terminal described below.

Run all tests with `.\.venv\Scripts\python.exe -m pytest -q`. Lead tests use
temporary SQLite files and synthetic contact data.

## Automated lead activity

A successful submission automatically records creation and scoring events.
After validation, the lead service acquires a SQLite
write lock, checks for duplicates, inserts the lead, and calls the automation
service on the same connection. SQLite commits the lead and both events together
or rolls back all writes if any fails. Existing leads are preserved during initialization,
and activity history starts with submissions made after this feature is enabled.

| Activity column | Storage |
| --- | --- |
| `id` | Autoincrementing integer primary key |
| `lead_id` | Required integer foreign key to `leads.id` |
| `event_type` | Required text, supports `LEAD_CREATED`, `LEAD_SCORED`, and `LEAD_STATUS_UPDATED` |
| `description` | Required text describing the action without contact details |
| `created_at` | Required UTC ISO 8601 timestamp |

SQLite enforces foreign keys and one creation and scoring event per lead. Timestamp and
lead-and-timestamp indexes support internal queries and pagination. Activity
descriptions contain no contact details or enquiry text. The chatbot and
submission CLI do not offer activity retrieval.

To demonstrate against an isolated database in PowerShell, run the existing
lead CLI with a unique temporary path and enter the synthetic details above:

```powershell
$env:LEADS_DB_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("codenixia-demo-" + [guid]::NewGuid() + ".db")
.\.venv\Scripts\python.exe lead_cli.py
.\.venv\Scripts\python.exe lead_cli.py
.\.venv\Scripts\python.exe -c "from services.automation_service import list_activities; print(list_activities())"
Remove-Item Env:LEADS_DB_PATH
```

Repeat the same synthetic details for the second submission within five minutes.
The internal query should show two events with the same lead ID printed by the
first submission. The workflow runs synchronously.

## Administrator terminal

From the project folder in PowerShell, set or rotate the administrator
credentials and start the admin terminal:

```powershell
.\.venv\Scripts\python.exe setup_admin.py
.\.venv\Scripts\python.exe admin_cli.py
```

Choose a username and enter a password of 8 to 1,024 characters twice.
PowerShell masks password input with asterisks. Other terminals can use hidden input. Setup writes `ADMIN_USERNAME`,
`ADMIN_PASSWORD_HASH`, and `ADMIN_PASSWORD_SALT` to the local `.env` and
preserves the Gemini and database settings. The digest and independently
generated 32-byte salt are each stored as 64 hexadecimal characters. Password
verification uses PBKDF2-HMAC-SHA256 with 600,000 iterations and a constant-time
comparison.

Admin operations require an opaque session token. One session can be active
per process. Logout, expiry, or a subsequent successful login invalidates the
previous token. Set `ADMIN_SESSION_SECONDS` to change the 1,800-second lifetime.
Five consecutive failed logins trigger a process-wide lockout, which defaults
to 300 seconds and can be changed with `ADMIN_LOCKOUT_SECONDS`. Both settings
accept 1 to 86,400 seconds. Credentials, session tokens, and failed attempt
details are kept out of terminal responses. Failed-attempt state and sessions
live in memory, reset on restart, and are unsuitable for distributed production.

To demonstrate with synthetic records, set the temporary `LEADS_DB_PATH`
described above, submit a synthetic lead through `lead_cli.py`, then run
`admin_cli.py`. Use menu option 1 for dashboard statistics and option 5 to
change the synthetic lead to `Contacted`. Option 6 shows the resulting activity.
The search box matches literal text in names, emails, and areas of interest.
List, search, filter, and activity views support offsets, with 20 items per
terminal page. Dashboard statistics include totals and groups by status,
interest, and UTC submission date.

Status changes and their `LEAD_STATUS_UPDATED` events commit in one SQLite
transaction. A no-op produces no event. The migration retains prior activity
rows and enforces one `LEAD_CREATED` event per lead while allowing multiple
status changes. Each status event records only the old and new status.
SQLite data is local and unencrypted at rest. The admin terminal displays
personal information after authentication, so use synthetic records for demos.

Run the full suite with `.\.venv\Scripts\python.exe -m pytest -q`. The tests
use synthetic credentials and temporary databases.

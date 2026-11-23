# Indico Participant Management Dashboard

A Streamlit application for managing Indico event registrations, reviewing participant information, processing assessment results and carrying out bulk registration approval or rejection.

## Features

- **Authentication:** administrator and champion account roles, with salted PBKDF2-HMAC-SHA256 password hashes.
- **Event management:** configure multiple Indico events and registration forms.
- **Participant dashboard:** view, filter and download participant registration data.
- **Synchronisation:** incremental and full registration synchronisation through the Indico API.
- **Assessment processing:** upload assessment CSV files, match participants by email, use the highest score for duplicate email entries, and prepare approval/rejection decisions against a configurable pass mark.
- **Bulk actions:** approve or reject registrations in Indico, re-read each registration to verify its resulting state, and append an audit record.

Only participants with a `pending` registration status are included in assessment approval/rejection decisions. Participants absent from the assessment CSV are left unchanged. Assessment processing uses all participants in the selected event, not only the rows currently visible through dashboard filters.

## Project structure

```text
indico-participant-manager/
├── dashboard.py
├── participant_manager/
│   ├── __init__.py
│   ├── paths.py
│   ├── auth.py
│   ├── assessment.py
│   ├── fetch_data.py
│   └── indico_actions.py
├── scripts/
│   ├── manage_users.py
│   └── sync_events.py
├── data/
│   └── .gitkeep
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

Runtime files are created in `data/`:

| File | Purpose |
|---|---|
| `events.json` | Configured Indico events and registration form IDs. |
| `users.json` | Local user accounts, password hashes, roles and optional locations. |
| `event_<event_id>_form_<form_id>.csv` | Cached participant registration data for an event/form. |
| `sync_status.json` | Last synchronisation time, counts and errors. |
| `action_log.csv` | Audit history of attempted approval/rejection actions. |

These runtime files contain sensitive information and are excluded from Git.

## Requirements

- Python 3.10 or later (confirm compatibility with the Python version used in your deployment environment).
- Network access to the configured Indico instance.
- An Indico API token with the permissions required to read and manage registrations.

## Installation

Clone the repository and enter the project directory:

```bash
git clone <repository-url>
cd indico-participant-manager
```

Create and activate a virtual environment.

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Set the Indico API token and base URL in `.env`:

```env
INDICO_API_TOKEN=your_indico_api_token
INDICO_BASE_URL=https://indico.global
```

Do not commit `.env` or share the API token. Restrict filesystem permissions on `.env` and the `data/` directory.

## Initial administrator account

Create an administrator account:

```bash
python scripts/manage_users.py add admin --role admin
```

Create a champion account with an associated location:

```bash
python scripts/manage_users.py add champion01 --role champion --location "University of Pretoria"
```

List accounts:

```bash
python scripts/manage_users.py list
```

Delete an account:

```bash
python scripts/manage_users.py delete champion01
```

The location is stored with the champion account. The current dashboard code does not yet enforce campus/location-based data filtering; do not treat the location field alone as an access-control boundary.

## Run the dashboard

From the project root:

```bash
streamlit run dashboard.py
```

## Configure events

Sign in as an administrator. Use **Add event** in the sidebar and provide the Indico event ID and registration form ID. The application saves the event configuration and attempts an initial synchronisation.

## Synchronise registrations

Run an incremental synchronisation:

```bash
python scripts/sync_events.py
```

Run a full synchronisation (re-fetch all listed registrations):

```bash
python scripts/sync_events.py --full
```

The dashboard also provides **Refresh** and **Full refresh** controls for administrators.

### Optional cron schedule

Example: run an incremental synchronisation every ten minutes. Replace the paths with the absolute paths used on the server.

```cron
*/10 * * * * cd /path/to/indico-participant-manager && /path/to/indico-participant-manager/.venv/bin/python scripts/sync_events.py >> /path/to/indico-participant-manager/sync.log 2>&1
```

The cron user must be able to read `.env` and write to `data/`.

## Process assessment results

1. Select the relevant event in the dashboard.
2. Expand **Process assessment results (CSV)**.
3. Upload the assessment results CSV.
4. Confirm the detected email and points columns, changing them if necessary.
5. Set the pass mark.
6. Review the proposed approvals, rejections, already-processed participants, unmatched emails and invalid scores.
7. Select **Apply decisions** and review the confirmation summary.
8. Confirm to submit the registration actions to Indico.

Matching is case-insensitive and whitespace-insensitive. If an email has multiple valid score entries, the highest score is used. A score equal to the pass mark is a pass. Only registrations whose current status is `pending` are acted on. Participants not represented by a usable email/score match are not acted on.

## Audit and verification

For each attempted registration action, the application re-reads the registration from the Indico check-in API and records the resulting status and outcome in `data/action_log.csv`. The bulk action process stops after the configured number of consecutive failures. Review the audit log and Indico registration records after a bulk operation.

## Security and operational notes

- Keep `.env`, `data/users.json`, participant CSV files and audit logs private.
- Use HTTPS when exposing the dashboard beyond localhost or a trusted internal network.
- Restrict access to the server and application data directory.
- Back up event configuration, user records and audit logs securely.
- Review user permissions before granting accounts.
- The current application uses local JSON and CSV files. Multiple concurrent application workers or instances may require a database and stronger file-locking/transaction controls.
- Champion location scoping is not currently enforced by the dashboard and must be implemented and tested before using champion accounts for restricted campus access.

## Development and testing

The assessment decision logic is separated from the Streamlit interface so it can be tested independently. Before production deployment, add automated tests covering email matching, duplicate results, malformed scores, pending/non-pending registration states, API failures and audit logging.

## License

Add the applicable project licence and ownership information before publishing or distributing this repository.

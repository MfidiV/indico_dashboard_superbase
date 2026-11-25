
# Server Security and Data Protection

## 1. Runtime Data Directory

The application stores runtime data in the `data/` directory. This includes:

- `users.json` – user accounts, roles and password hashes.
- `events.json` – event information.
- `sync_status.json` – synchronisation status.
- `action_log.csv` – dashboard activity records.
- Event participant CSV files.

Runtime data must not be committed to Git or made publicly accessible.

## 2. Linux File Permissions

The production server uses the following permissions:

| Resource | Permission | Purpose |
|---|---:|---|
| `data/` | `700` | Restricts directory access to its owner |
| Runtime JSON files | `600` | Restricts file access to its owner |
| Participant CSV files | `600` | Protects participant information |
| Application log | `600` | Restricts access to application logs |

The application data directory is owned by `ubuntu:ubuntu`.

## 3. Default File Creation Permissions

The Streamlit application is started with a restrictive Linux umask:

```bash
cd ~/apps/indico_dashboard

umask 077

nohup .venv/bin/streamlit run cssadmin_dashboard.py \
    --server.port 8503 \
    --server.address 127.0.0.1 \
    > css_dashboard.log 2>&1 &
```

The `umask 077` setting prevents newly created files and directories from granting permissions to group or other users by default.

Existing files retain their current permissions. Check permissions when new runtime data is generated.

## 4. Deployment Security Requirements

- Keep runtime data outside Git tracking.
- Maintain restrictive permissions on the `data/` directory.
- Run Streamlit as the unprivileged `ubuntu` user, not root.
- Bind Streamlit to `127.0.0.1` and expose it through Nginx.
- Retain the Nginx IP access restriction for the CHPC network.
- Protect backups containing participant information and authentication records.
- Never store passwords in plain text.

## 5. Verification Commands

Check directory and log permissions:

```bash
stat -c '%a %U:%G %n' data css_dashboard.log
```

Expected:

```text
700 ubuntu:ubuntu data
600 ubuntu:ubuntu css_dashboard.log
```

Check the running application:

```bash
ps -ef | grep '[s]treamlit run cssadmin_dashboard.py'
```

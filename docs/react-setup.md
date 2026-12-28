# React, FastAPI and Supabase setup

## Working local application

The new dashboard runs at http://127.0.0.1:8600. It uses the existing real Kafka/Spark replay snapshots. The legacy Streamlit dashboard remains at port 8501.

From the repository root, run the following once.

```sh
.venv/bin/python -m pip install -r requirements.txt
make web-install
make web-build
make api
```

Start Kafka and the Spark consumer in separate terminals using make broker and make consumer. Start a concurrent ten-case replay with the following command.

```sh
.venv/bin/python stream.py produce --all-patients
```

The FastAPI background worker reads new snapshot revisions, groups finalized detector flags into incidents and publishes a versioned JSON snapshot over one WebSocket. The React UI updates keyed patient cards without reloading the document. Historical incidents are silent after refresh or reconnect. Notifications expire after ten seconds. Red cards stay open until explicit incident IDs are acknowledged. Local acknowledgments persist in outputs/alerts.sqlite3.

The server supports a single worker for this file-backed prototype. Do not launch multiple API workers against this local state. The detail view offers selectable nine-channel Plotly charts, recent/entire/context windows, episodes, data quality, parameter catalog and thesis comparison tabs. Hosted chart windows use bounded samples; diagnostic counts use full-resolution received data.

## Connect a new Supabase project

1. Create a Supabase project in your chosen organization and region. Check the project plan and cost before creating it.
2. Apply all SQL files in supabase/migrations/ in filename order through a migration tool or the SQL editor. Migration 002 adds display state, replay source, restricted acknowledgment RPC and Realtime membership. On an existing project, reconcile its migration history first rather than blindly replaying table/policy creation.
3. Create a reviewer in Supabase Auth. Use its user UUID as SUPABASE_OWNER_ID.
4. Copy .env.example to .env and populate the URL, publishable key, server secret key and owner UUID. Keep the server secret key on the server.
5. Export these variables into the API environment using your process manager. Restart make api. The default command does not automatically load .env.
6. Open the React dashboard and sign in with the configured reviewer's email and password.

The service automatically detects a complete Supabase configuration. Incomplete backend configuration fails startup rather than silently writing to the local database.

The worker upserts latest patient state and inserts incidents idempotently. Repeated writes never overwrite hosted acknowledgment timestamps. Hosted acknowledgment uses the authenticated reviewer's UUID. Row policies restrict reads to the replay owner. Browser clients receive the publishable key only. Privileged credentials remain in the backend.

Local mode uses Supabase Auth plus the FastAPI WebSocket. Hosted cloud mode reads owner-restricted snapshots directly from Supabase and subscribes to Realtime, with a periodic reconciliation fetch. The two modes are alternatives. The local publisher remains necessary for new recorded readings to reach the hosted app.

For cloud builds, copy web/.env.example to ignored web/.env.cloud.local or configure the two VITE_ variables in Vercel. These values are browser-safe configuration; the server secret must not use a VITE_ prefix. The existing deployment is live on Vercel with Supabase; fresh-project setup still needs its own policies and reviewer verification.

## Verification

```sh
.venv/bin/python -m unittest test_backend test_history test_alerts
npm run build --prefix web
```

Tests verify that explicit acknowledgments preserve newer incidents and repeated Supabase inserts do not reset acknowledgment state. Use the actual replay to check card updates, notification timing, history and reconnect behavior.

No patient files, keys or model checkpoints are included in the Git repository. Frontend build output and node_modules are ignored. Commit web/package-lock.json with source files for reproducible installs.

## Created hosted project

Create a free Supabase project in your own account. Configure its connection details locally; no account-specific identifiers or keys are included in this repository.

## Guided reviewer setup

Open http://127.0.0.1:8600/setup on the same computer as the API. This one-time page validates the server key against the project's tables, creates or verifies a reviewer email/password, and activates Supabase storage immediately. The API automatically loads the saved configuration on later restarts.

The secret is saved in outputs/supabase-config.json using file permissions 0600. The outputs folder is ignored by Git. The reviewer password is sent to Supabase but is not written to disk. The setup page is disabled after successful configuration. It cannot change billing or the project plan.

The reviewer is created through the server-side Auth Admin API as email-confirmed, using the email you enter. Use an email you control. Subsequent sign-in uses the ordinary Supabase password flow. Existing local acknowledgment times are imported into hosted history on first insertion and are never overwritten on repeated sync.

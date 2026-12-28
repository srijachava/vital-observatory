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

The server supports a single worker for this file-backed prototype. Do not launch multiple API workers against this local state. The detail view offers all nine vital signs over 300 readings, with all nine latest vital values beside it. Streamlit retains the more extensive thesis and waveform analysis views.

## Connect a new Supabase project

1. Create a Supabase project in your chosen organization and region. Check the project plan and cost before creating it.
2. Apply supabase/migrations/001_patient_monitoring.sql through a migration tool or the SQL editor.
3. Create a reviewer in Supabase Auth. Use its user UUID as SUPABASE_OWNER_ID.
4. Copy .env.example to .env and populate the URL, publishable key, server secret key and owner UUID. Keep the server secret key on the server.
5. Export these variables into the API environment using your process manager. Restart make api. The default command does not automatically load .env.
6. Open the React dashboard and sign in with the configured reviewer's email and password.

The service automatically detects a complete Supabase configuration. Incomplete backend configuration fails startup rather than silently writing to the local database.

The worker upserts latest patient state and inserts incidents idempotently. Repeated writes never overwrite hosted acknowledgment timestamps. Hosted acknowledgment uses the authenticated reviewer's UUID. Row policies restrict reads to the replay owner. Browser clients receive the publishable key only. Privileged credentials remain in the backend.

The API forwards database-backed updates over WebSockets. The current React client uses Supabase Auth and the FastAPI WebSocket, rather than a second direct Supabase Realtime subscription. This keeps event ordering and notification deduplication in one path. A direct Realtime subscription can be added when multiple independent workers are introduced.

A hosted Supabase connection must be tested against a real project before describing cloud storage as deployed. Mock adapter tests cover request shape and acknowledgment preservation only. Deploying a public API also requires TLS and a suitable server process manager.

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

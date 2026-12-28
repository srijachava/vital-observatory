# Vital Observatory architecture

## Goal

Provide a responsive patient dashboard with incremental updates, durable incident history and explicit human acknowledgment. Preserve Kafka and Spark for the report workflow. The current Streamlit application remains the working prototype during migration.

## Target design

```mermaid
flowchart LR
    V[VitalDB replay producer] --> K[Kafka]
    K --> S[Spark and saved models]
    S --> W[Incident persistence worker]
    W --> P[Supabase PostgreSQL]
    P --> R[Authorized Realtime channel]
    R --> U[React and TypeScript dashboard]
    U --> A[FastAPI acknowledgment API]
    A --> P
    P --> A
```

## Responsibilities

| Service | Responsibility |
|---|---|
| React + TypeScript + Vite | Responsive patient grid, stable card identity, charts and ten-second notifications |
| TanStack Query | Initial snapshot, request retries and reconnect reconciliation |
| Tailwind CSS | Shared design tokens and mobile layouts |
| Plotly.js | Detailed waveform inspection, with stable chart state |
| FastAPI | Validated read APIs, acknowledgment transactions and health endpoints |
| Supabase PostgreSQL | Patient/procedure mapping, latest status, incident history and reviewer state |
| Supabase Auth | User identity for hosted viewing and acknowledgment |
| Supabase Realtime | Authorized status and incident updates |
| Kafka + Spark | Ordered ingestion, temporal features and model scoring |
| Persistence worker | Idempotent writes, incident grouping and retry handling |

Frontend state updates individual records by case ID. Do not rebuild or reorder the entire page for each incoming reading. Keep focus stable while an acknowledgment is in progress. Sort unaddressed incidents first, using a stable case-ID tie break.

## Alert behavior

1. Keep raw per-second model outputs separate from actionable incidents.
2. Retain the prototype rule of three finalized flags within ten seconds, with a 60-second quiet gap defining a new incident. These settings need evaluation.
3. Persist an incident once. Additional evidence updates the same record.
4. Keep the patient red while any incident requires review.
5. Acknowledge explicit incident IDs. An incident arriving during that request remains unaddressed.
6. Persist reviewer identity and time. Addressing an incident records workflow state.
7. Show historical incidents silently on first load. Notify only for events after the subscription baseline.
8. On reconnect, fetch the database snapshot to recover missed updates. Deduplicate using incident ID.
9. Toasts last at most ten seconds. Chart and card state remain available afterward.

## API contract

- GET /health returns service readiness.
- GET /api/replays returns replay sessions.
- GET /api/replays/{id}/patients returns latest patient status and open incident counts.
- GET /api/replays/{id}/incidents?cursor=... returns paginated history.
- GET /api/replays/{id}/cases/{caseid}/readings returns a bounded chart window.
- POST /api/incidents/address accepts explicit incident IDs and returns updated records.

These endpoints are proposed. They are not yet implemented.

## Storage strategy

Store one latest-status record per case and replay. Batch writes once per processing interval. Store incident summaries and changed readings in PostgreSQL. Keep bulk waveform archives in files or object storage. Do not broadcast every raw channel sample to every browser.

The starter migration defines replay ownership and row policies. Before a hosted launch, add a worker-specific role and project configuration. Never expose privileged backend keys to the browser.

## Deployment

Begin locally with the existing processing services. Run the frontend and API separately during migration. After validation, host the frontend as static assets, the API and processing on a Linux server, and state in Supabase. Supabase alone does not run the continuous Python/Java pipeline.

No hosted project has been created. No credentials, patient files or model files have been uploaded.

## Migration stages

1. Approve event contracts and validate the starter schema in a disposable local database.
2. Add a worker that mirrors latest status and incidents without changing model thresholds.
3. Implement FastAPI reads and explicit incident acknowledgment.
4. Implement the responsive React grid and connect live updates.
5. Compare IDs, scores, incident grouping and acknowledgment behavior against the existing prototype.
6. Test ten-patient updates, reconnects, repeat messages and simultaneous acknowledgments.
7. Switch the dashboard entry point after parity checks pass.

## Acceptance checks

- Ten patient cards remain visible without periodic page refreshes.
- Selecting a patient preserves chart zoom across status updates.
- Duplicate events do not create duplicate history rows or notifications.
- Acknowledging existing incidents cannot hide a newer incident.
- Reopening the page produces no historical pop-up storm.
- Private replay data is accessible only to authorized users.
- Processing delays and offline connections are visible.

## Implementation status

React + TypeScript, the responsive card grid, a bounded nine-signal chart endpoint, the FastAPI WebSocket service, explicit incident acknowledgment and Supabase Auth/storage adapters are implemented. Local mode runs against existing Kafka/Spark snapshots and SQLite history.

The API owns the live event connection. Hosted Supabase state is forwarded through this same connection, avoiding two competing event sources. Supabase project creation, migration execution and hosted integration verification remain pending the account connection.

The frontend currently uses lightweight SVG signal charts and CSS design tokens rather than Plotly.js and Tailwind. This reduces dependencies while preserving responsive layout and individual DOM updates. TanStack Query is not currently required by the bounded snapshot/reconnect implementation.

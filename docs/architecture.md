# Implemented architecture

```mermaid
flowchart LR
  V[VitalDB API] --> C[Local one-second CSV]
  C --> T[Incremental training]
  T --> M[Saved models]
  C --> K[Kafka replay producer]
  K --> S[Spark Structured Streaming]
  M --> S
  S --> P[Local Parquet snapshots]
  P --> F[FastAPI background publisher]
  F --> D[Supabase PostgreSQL]
  D --> R[Supabase Realtime]
  R --> U[React dashboard on Vercel]
  U --> A[Supabase Auth and acknowledgment RPC]
  A --> D
  P --> L[Local Streamlit dashboard]
  F --> W[Local React via API/WebSocket]
```

## Runtime responsibilities

| Component | Implemented behavior |
| --- | --- |
| Kafka | Single-node KRaft broker; loopback; topic `patient-data-topic`; ordered per-case batches |
| Spark | Local Structured Streaming, model-version offset checkpoints; scikit-learn inference on driver |
| Model state | Trusted local joblib; updates between replays, never from held-out data |
| Parquet | Complete case snapshots written atomically under model version and replay ID |
| FastAPI | Two-second refresh worker, file-signature caching, diagnostics, incident grouping and idempotent publication |
| Supabase | Owner-scoped replay/status/incident tables; Auth; Realtime; invoker acknowledgment RPC |
| React | Authenticated snapshots, debounced Realtime reconciliation, stable card IDs, Plotly chart updates and responsive CSS |
| Vercel | Static cloud-mode frontend; GitHub `main` auto-deploy; no Kafka/Spark runtime |
| Streamlit | Original local research interface at port 8501 |

The frontend uses React state and CSS, not TanStack Query or Tailwind. Hosted mode connects directly to Supabase; local mode uses FastAPI WebSockets. These are alternative connections, not competing subscriptions.

## Alert semantics

Raw model flags, adjacent-value changes and grouped incidents are separate. An incident needs three finalized flags in ten seconds; a quiet gap greater than 60 seconds starts a new incident. Red cards reflect unaddressed incidents for the selected detector and appear first. Addressing explicit IDs does not acknowledge newer arrivals. History persists reviewer identity and timestamp. Initial snapshots and reconnect baselines suppress historical notifications. New notifications expire within ten seconds.

Publication inserts incidents idempotently without overwriting stored acknowledgment. It does not continuously revise every incident summary as later flags arrive. Full chart archives stay local; PostgreSQL receives latest status, bounded chart samples and diagnostic summaries. A periodic snapshot reconciliation recovers missed Realtime events.

## Implemented local endpoints

| Route | Purpose |
| --- | --- |
| `GET /health` | Readiness |
| `GET /api/config` | Browser-safe configuration |
| `GET /api/snapshot` | Authorized current replay snapshot |
| `GET /api/cases/{case_id}/readings` | Bounded selected-signal readings |
| `POST /api/incidents/address` | Explicit-ID acknowledgment with replay guard |
| `WS /api/live` | Authorized snapshots |
| `GET /setup`, `POST /api/setup` | One-time loopback setup before hosted configuration |

## Security and deployment limits

Only browser-safe URL/publishable configuration is in Vercel environment settings. The service/server secret stays local. Reviewer access is enforced by Auth, owner-scoped RLS and column-specific acknowledgment grants. No anonymous table reads are granted. SQL migrations are versioned for fresh-project setup; they are not automatically applied by frontend deployment.

The deployed website and saved state remain accessible when local processing stops. New readings require the producer, broker, Spark consumer and publisher to run. Stopped feeds are marked stalled. This is not an always-on cloud processing service, a clinical system or a measured distributed-load benchmark.

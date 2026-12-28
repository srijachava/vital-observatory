# Scalable Real-Time Patient Monitoring System

**Vital Observatory** is the working dashboard for this thesis-based research project. It uses Apache Kafka and Spark Structured Streaming to replay recorded VitalDB patient vitals, compute temporal features, and identify unusual observations using Isolation Forest, One-Class SVM, and sequence voting. A reviewer can inspect patient-specific charts, live alerts and changed readings, then record that a concern has been addressed.

[Open dashboard](https://vital-observatory.vercel.app) · [Thesis alignment](docs/thesis-alignment.md) · [Architecture](docs/architecture.md) · [Deployment](docs/vercel-deployment.md)

![Checks](https://github.com/srijachava/vital-observatory/actions/workflows/tests.yml/badge.svg)

The project title follows the supplied résumé. The thesis is *Real-Time Anomaly Detection in Patient Vitals on Big Data Using Apache Spark*. This repository contains the reproducible local pipeline and a React/Supabase extension. Recorded-data replay is a simulation, and model scores are not calibrated clinical risk scores.

## What works

- Ten patient cards with de-identified patient IDs (`subjectid`) and procedure IDs (`caseid`).
- Kafka replay, Spark micro-batch inference, checkpointed offsets and per-replay snapshots.
- Case-at-a-time model updates with a fixed held-out set.
- Nine selectable vital channels, waveform charts, detector comparisons, data quality, a parameter catalog and a thesis benchmark view.
- Grouped alerts with changed-vital context; red cards persist until explicit **Concern addressed** action.
- Reviewer login, owner-restricted Supabase data and acknowledgments saved across devices.
- Notifications expire within ten seconds; historical incidents load silently after refresh.
- Vercel production deployment automatically follows pushes to `main` in this private repository.

## Current scope and evidence

| Item | This implementation |
| --- | --- |
| Dataset | Convenience sample of 10 VitalDB cases; locally prepared sample has 139,359 one-second rows |
| Split | 7 training / 3 held-out cases for the original ten-case sample; seed 42 |
| Streaming check | A ten-case replay of 600 readings per case was checked end to end (6,000 readings) |
| Processing | Kafka and Spark local mode; scikit-learn inference executes on the Spark driver |
| Online app | React on Vercel Hobby; Supabase Auth, PostgreSQL and Realtime |
| Live availability | New readings require the local broker, consumer, producer and publisher to run |
| Accuracy | Thesis numbers are references, not independently reproduced results |
| Latency and scale | Sub-second latency and full-dataset distributed throughput are not benchmarked here |

The résumé describes a Dataproc-based distributed system and larger-scale/latency results. The thesis describes the broader VitalDB dataset. This repository does not claim that its ten-case demo processed all 6,388 cases or reproduced those performance claims. See the [report-to-code comparison](docs/thesis-alignment.md).

## Quick start: no patient data or cloud account required

Use Python 3.12, Node.js 22 or newer and npm. Run commands from the repository root.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
make test
.venv/bin/python detector.py --demo
npm ci --prefix web
npm run build --prefix web
make api
```

Open `http://127.0.0.1:8600`. The interface starts locally; patient cards wait for Kafka replay snapshots and the patient lookup. The synthetic demo writes offline results to `outputs/demo` and does not populate the live dashboard. It is a pipeline smoke test, not an accuracy benchmark. Stop services with Ctrl+C.

## Download and prepare VitalDB

Use the [VitalDB Open Dataset API](https://vitaldb.net/docs/?documentId=API%2FWeb_API_OpenDataset.md), subject to its dataset terms. No patient recordings are included in GitHub.

```sh
.venv/bin/python download.py --cases 10
.venv/bin/python prepare.py
.venv/bin/python patients.py
.venv/bin/python incremental.py
```

`download.py` selects the lowest eligible case IDs with exactly one track per required channel. `prepare.py` creates `Small_data.csv` and records raw observation coverage before filling gaps. Changing the sample overwrites local data: use a separate checkout for an independent experiment.

| Vital | CSV column | Unit |
| --- | --- | --- |
| Heart rate | `Solar8000/HR` | bpm |
| Arterial systolic / diastolic / mean pressure | `Solar8000/ART_SBP`, `ART_DBP`, `ART_MBP` (all prefixed `Solar8000/`) | mmHg |
| Body temperature | `Solar8000/BT` | °C |
| Respiratory rate | `Solar8000/RR` | breaths/min |
| Expired / inspired oxygen | `Solar8000/FEO2`, `Solar8000/FIO2` | % |
| End-tidal carbon dioxide | `Solar8000/ETCO2` | mmHg |

Each row also has unique `(caseid, time_index)` keys. `time_index` is elapsed case seconds, not wall-clock time. Patient identity comes from the API lookup rather than an invented name.

## Run the streaming demonstration

Install a full Java 21 JDK and set `JAVA_HOME`, or place the prepared macOS JDK at `.venv/jdk21/Contents/Home`. `broker.sh` currently uses that macOS path; adjust it for another OS. Install Kafka and connector JARs:

```sh
bash setup_stream.sh
```

Run each service once in a separate terminal, after preparing data and training:

```sh
# Terminal 1: Kafka, loopback port 19092
make broker
# Terminal 2: Spark Structured Streaming
make consumer
# Terminal 3: React build and FastAPI publisher, port 8600
make web-build
make api
# Terminal 4: ten concurrent recorded cases, 600 seconds each
make replay-all
```

The default producer sends ten recorded seconds per case each wall-clock second. A 600-row replay therefore takes roughly a minute plus processing time. Use `--interval 0` for accelerated checks. The latest 99 predictions can remain provisional until their sequence windows close. Seven cards are training-data replays for demonstration; they must not be treated as held-out evaluation.

The original Streamlit interface is also available with `make dashboard` at port 8501. For batch pandas/Spark parity, run `detector.py --csv Small_data.csv`, `spark_run.py`, then `verify.py`. `verify_replay.py` compares a **complete held-out replay** against the matching full offline incremental predictions; it is not suitable for a truncated 600-row all-patient replay.

## Models and alerts

For each signal, `detector.py` computes the current value, first difference, mean and sample standard deviation over inclusive `[t-5, t]`: 36 features. Null feature values become zero.

`incremental.py` preserves a seeded case split, skips previously trained IDs, and updates between replays. Isolation Forest starts with 100 trees, uses a fixed initial scaler and adds at least one tree per subsequent case (one per 50 rows). One-Class SVM is refitted on up to 10,000 sampled rows from the ten most recent training cases, using cumulative scaling. Held-out observations never retrain the model. Restart the consumer after changing its model checkpoint.

Negative model decisions provide votes. A 100-point window containing **at least 60** suspicious seconds gives a sequence vote to its covered rows. Two votes flag a point; one vote also flags it when the mean raw model decision is below -0.1. The separate case warning checks greater than 30% individual-model flags or greater than 20% sequence coverage.

An actionable incident requires at least three finalized flags within ten seconds and a new incident begins after a quiet gap greater than 60 seconds. These are prototype workflow settings, not validated clinical thresholds. A numerical change alone is not an anomaly. The latest raw-flag panel is separate from grouped unaddressed incidents. Changed vitals provide context, not causal attribution.

## Hosted dashboard and private configuration

The website uses the same reviewer email/password configured in Supabase. No ChatGPT or Vercel login is required for visitors. Access is restricted by Supabase authentication and owner-scoped row-level security.

For a fresh Supabase project, apply the SQL files in `supabase/migrations/` in filename order, then follow [React and Supabase setup](docs/react-setup.md). Local guided setup is available at `http://127.0.0.1:8600/setup` before Supabase has been configured.

Copy `.env.example` for server configuration and `web/.env.example` for browser build configuration. The server loads environment variables or its ignored `outputs/supabase-config.json`; it does not automatically load a root `.env` file. Export values into the process environment or use guided setup. Cloud builds read `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` from Vercel settings or ignored `web/.env.cloud.local`.

**Never put the server secret, service-role key, reviewer password or patient exports in GitHub or a `VITE_` variable.** The publishable browser key is visible in compiled JavaScript by design. It is kept out of GitHub; it is not a privileged server secret. Only the browser-safe configuration is set on Vercel. Kafka/Spark and the server secret remain local.

Vercel Root Directory is `web`, install command is `npm ci`, build command is `npm run build:cloud`, output is `dist`, and production branch is `main`. The existing deployment uses the free Hobby plan; quotas still apply. Supabase does not run the continuous Kafka/Spark pipeline. See [deployment details](docs/vercel-deployment.md).

## Repository map

| Path | Responsibility |
| --- | --- |
| `download.py`, `prepare.py`, `patients.py` | API retrieval, cleaning, coverage and de-identified identity lookup |
| `detector.py`, `spark_run.py` | Shared temporal rules and batch baseline |
| `incremental.py`, `stream.py` | Incremental state, replay producer and Spark consumer |
| `alert_history.py`, `alerts.py` | Grouped incidents, acknowledgments and adjacent-value comparisons |
| `backend/` | FastAPI, snapshot publishing, diagnostics, setup and storage adapter |
| `web/` | React/TypeScript dashboard and Vercel configuration |
| `dashboard.py`, `premium.css` | Original Streamlit dashboard |
| `thesis_eval.py`, `v2_pipeline.py` | Thesis comparison, rule-reference evaluation and separate ablations |
| `supabase/migrations/` | Schema, ownership policies, acknowledgment RPC and Realtime membership |
| `test_*.py`, `.github/workflows/` | Synthetic unit tests and Python/frontend CI |

## Verification and limitations

Run `make test`, `make web-build` and `make web-cloud-build`. GitHub Actions checks Python tests and frontend builds without patient data, a live broker or deployment keys. These checks do not establish production scalability or medical validity.

Raw gaps are forward/backward filled within each case; entirely missing channels use global nonzero medians. Backward filling uses future data, so the replay is not a prospective bedside evaluation. Negative artifacts remain and sparse channels can become long constant segments. Inspect `data/coverage.csv`; the original sample has especially sparse arterial pressures in case 32. Fit fallback statistics on training cases before extending evaluation to incomplete cohorts.

No clinician-adjudicated ground truth was supplied. `thesis_eval.py` uses transparent rule-reference labels and does not reproduce the thesis's original annotation set. Online plots use bounded samples for delivery; counts and diagnostics use full-resolution received readings. This is a research demonstration, not a clinical monitoring or diagnostic service.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for development checks and [SECURITY.md](SECURITY.md) for credential handling. Do not attach patient data, credentials or the private thesis/résumé to issues or pull requests. No software license grant has been selected for this private repository; dataset reuse follows VitalDB's separate terms.

## References

- Supplied thesis: *Real-Time Anomaly Detection in Patient Vitals on Big Data Using Apache Spark*, academic year 2024–2025; see [section/page mapping](docs/thesis-alignment.md). The PDF remains local.
- Lee et al., *VitalDB, a high-fidelity multi-parameter vital signs database in surgical patients*, Scientific Data (2022), [doi:10.1038/s41597-022-01411-5](https://doi.org/10.1038/s41597-022-01411-5).

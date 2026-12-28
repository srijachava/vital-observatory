# Patient time-series anomaly detection

First offline milestone based on the supplied thesis and mjfinal.py. Run from BIGDATA with the prepared Python 3.12 environment.

```sh
.venv/bin/python detector.py --demo
.venv/bin/python -m unittest
.venv/bin/python detector.py --csv "/path/to/Small_data.csv"
```

To recreate the environment, run `python3.12 -m venv .venv` and `.venv/bin/python -m pip install -r requirements.txt`.

Use a numeric CSV with a unique row per case and time, at least two cases and these headers.

```
caseid,time_index,Solar8000/HR,Solar8000/ART_SBP,Solar8000/ART_DBP,Solar8000/ART_MBP,Solar8000/BT,Solar8000/RR,Solar8000/FEO2,Solar8000/FIO2,Solar8000/ETCO2
```

The demo injects shifts at indices 130 through 209 in the three held-out cases. It checks pipeline behavior only. Each run replaces predictions.csv and models.joblib in outputs/demo or outputs/batch. Predictions contain held-out case and time keys, raw decision scores, the sequence flag, hybrid score and anomaly flag. Lower decision scores indicate more unusual observations. The saved bundle contains both models, feature names, training IDs and scaler. Keep patient outputs private.

The detector sorts each case and builds 36 features using current values, first differences, means and sample standard deviations over [t-5,t]. Missing features become zero as in the script. Review missingness before interpreting results. A seeded 70/30 case split keeps test cases out of scaling and fitting. The sequence vote covers each 100-row window with at least 60 flags from either model. This uses future observations. Two votes flag a row, as does one vote with mean raw decision score below -0.1.

## Real VitalDB sample and Spark run

From BIGDATA, run the following in order. Spark needs a full Java 21 JDK in JAVA_HOME or the prepared .venv/jdk21/Contents/Home and local loopback access.

```sh
.venv/bin/python download.py --cases 10
.venv/bin/python prepare.py
.venv/bin/python detector.py --csv Small_data.csv
.venv/bin/python spark_run.py
.venv/bin/python verify.py
```

Source is the [VitalDB Open Dataset API](https://vitaldb.net/docs/?documentId=API%2FWeb_API_OpenDataset.md). Cite Lee et al., VitalDB, a high-fidelity multi-parameter vital signs database in surgical patients, Scientific Data (2022), https://doi.org/10.1038/s41597-022-01411-5. Follow VitalDB terms for reuse.

The original case list was unavailable. We selected the lowest ten case IDs with exactly one track for every required signal. This convenience sample is not representative. data/manifest.csv records source track IDs. Keep data/raw for repeat runs. Increasing --cases changes the sample and overwrites results after rebuilding.

Each second from zero to the last observed second uses the last valid nonzero reading in that bin, then forward and backward filling within case. Global nonzero medians are a fallback for entirely missing tracks. No track required that fallback in this run. If extending to incomplete cases, estimate fallback statistics on training cases only for evaluation. data/coverage.csv records observed seconds before filling. Case 32 has only 204 seconds of observed arterial pressures in 3,918 seconds. Negative values and other potential sensor artifacts remain. Imputation can mask anomalies or create long constant segments.

Spark computes the 36 temporal and raw features locally. Both paths fit scikit-learn models in memory in one batch, retaining all nine signals per the script. The SVM uses up to 10,000 training rows. outputs/spark/cases.csv reports per-case fractions and applies the script's case rule, above 30% for either individual detector or above 20% for sequence flags. Point flags alone do not establish a case alert. No ground truth was provided. See below for the separate incremental and streaming workflow.

## Incremental learning, streaming and dashboard

The project environment is prepared. To reinstall, provide a full JDK 21 under .venv/jdk21/Contents/Home, then run `bash setup_stream.sh` (requires curl, tar and internet). Run all commands from BIGDATA. Train before starting the consumer.

```sh
.venv/bin/python incremental.py
.venv/bin/python -m unittest
```

The first training run reserves 30% of cases with seed 42. Each new eligible case updates outputs/incremental/model.joblib atomically. Reruns skip trained IDs and preserve the test set. To add cases, supply a cleaned CSV containing the original cases and additional unique case IDs with --csv. For an independent experiment use a separate project directory. Restart the consumer after model changes. Only load locally trusted checkpoints.

The first case sets the fixed forest scaler so existing trees retain valid thresholds. Each following case adds one tree per 50 rows (minimum one). The SVM uses running mean and variance, a 0.1 standard deviation floor and at most 10,000 resampled rows from the last ten cases, transformed together. Model updates occur between replays. Incoming test observations never retrain models.

Start each service once in a separate terminal. Stop each with Ctrl+C. Kafka runs in single-node KRaft mode on loopback. Spark uses local mode. Cloud storage and Dataproc are outside this local setup.

```sh
bash broker.sh
.venv/bin/python stream.py consume
.venv/bin/python -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open http://127.0.0.1:8501 and select Kafka replay in the sidebar. In another terminal start one producer command.

```sh
# 30-second demonstration
.venv/bin/python stream.py produce --case 4 --limit 300
# All test cases at 10 rows each second
.venv/bin/python stream.py produce
# Accelerated end-to-end check
.venv/bin/python stream.py produce --interval 0
```

The producer publishes ordered JSON batches to patient-data-topic. Each replay gets a new ID. The Spark Structured Streaming consumer checkpoints offsets per model and scores micro-batches on the driver. It expects contiguous cleaned timestamps beginning at zero. Five prior readings supply temporal context. At most 99 recent decisions remain provisional until future windows finish or the last batch arrives. The dashboard refreshes replay data every three seconds. A truncated demo closes its own sequence windows. The replay uses preprocessed records including backward fills, so this is a simulation.

Predictions are stored per case in outputs/live/MODEL_VERSION/REPLAY_ID. For a complete replay, substitute its actual folder below. The check compares vitals, timestamps, both scores, hybrid decisions and sequence flags against offline incremental predictions.

```sh
.venv/bin/python verify_replay.py outputs/live/MODEL_VERSION/REPLAY_ID
```

This local prototype rewrites each case snapshot as data arrives. Long continuous deployments would require bounded persistent storage, stream monitoring and independent validation. Offline evaluation and streaming agreement measure implementation consistency only.

See [VitalDB project specification](VitalDB.md) for the architecture, alert rules and milestones.

Patient IDs come from the VitalDB cases endpoint. Run `.venv/bin/python patients.py` to refresh data/patients.csv for the current manifest. The dashboard uses subjectid for patients and caseid for procedures. Missing mappings display as unavailable.

The proposed responsive web architecture and migration stages are documented in [docs/architecture.md](docs/architecture.md). This is a target design, separate from the running Streamlit implementation.

## React dashboard

The new React + TypeScript interface and FastAPI service run at http://127.0.0.1:8600 with live updates over WebSockets. Run make web-install, make web-build and make api. See [React and Supabase setup](docs/react-setup.md) for local execution, hosted storage configuration and verification.

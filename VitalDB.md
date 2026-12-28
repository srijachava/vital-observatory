# VitalDB anomaly detection — Agent & project specification

**Status** Local research prototype with batch evaluation, incremental training and Kafka replay  
**Platform** Responsive Streamlit dashboard, Python 3.12, Java 21 and local Spark

## 1. What is the project?

Replay recorded surgical vital signs and inspect unusual readings as they arrive. A reviewer can compare the values before and after a change, inspect a model flag and review a sustained sequence in context.

## 2. Problem

Nine signals change at different times. Some readings repeat because a sensor updates slowly or because preprocessing filled a gap. Marking every numerical difference as a detected anomaly would make ordinary activity indistinguishable from a model warning. The interface separates these events.

## 3. Existing tools and project focus

| View | Question it answers | Limitation |
|---|---|---|
| VitalDB dataset viewer | What did the source record? | Separate from local preprocessing |
| Incremental evaluation | What did the saved model flag across a held-out case? | Includes later context |
| Kafka replay | What can the model show with the rows received so far? | The latest 99 decisions may change |

## 4. Core features

- Choose a replay, case and detector. The default is the most recently updated Kafka replay.
- Read the latest red anomaly alert and blue reading change separately. Both show elapsed case time. The red card stays visible until superseded, even if the latest reading is unflagged.
- Open **Review changes and alerts** to browse detector flags or all changed seconds, newest first. The table groups simultaneous changes into one row. Signal selection filters the plots only.
- Watch a notification for newly flagged seconds while the selected replay is open. A first visit shows historical flags without announcing them as new.
- Select **Around a flag** to inspect 100 seconds on each side. Compare normalized signals and export the case CSV.

## 5. Architecture

```text
VitalDB HTTPS → track cache → one-second CSV
                              ├─ pandas or Spark batch features → batch baseline
                              ├─ incremental.py → model checkpoint → offline evaluation
                              └─ Kafka producer → patient-data-topic → Spark Structured Streaming
                                                            ↓
                                               saved models on driver
                                                            ↓
                                     per-replay Parquet → Streamlit alerts
```

The producer sends ten recorded seconds per wall-clock second. Spark reads JSON micro-batches. A snapshot is written to a temporary file and renamed so readers see a complete case snapshot. The browser refreshes every three seconds in replay mode.

## 6. Technology stack

| Component | Implementation |
|---|---|
| Acquisition and preparation | curl, pandas, NumPy |
| Training | scikit-learn, joblib |
| Messaging | Kafka in single-node KRaft mode, kafka-python |
| Stream processing | PySpark 4.0.1, Spark Kafka connector |
| Storage | CSV, model checkpoints, Parquet and Spark offsets |
| Interface | Streamlit, Plotly, responsive CSS |

## 7. Data models

- **Patient** uses VitalDB subjectid. data/patients.csv maps each selected procedure to its patient. Alerts, selectors and exports include patient identity. Missing mappings display as unavailable.
- **Case** uses integer caseid. A case identifies a procedure. The ten selected cases are a convenience sample.
- **Reading** uses unique (caseid, time_index) with elapsed seconds starting at zero. Solar8000 channels are HR, ART_SBP, ART_DBP, ART_MBP, BT, RR, FEO2, FIO2 and ETCO2.
- **Prediction** adds forest_score, svm_score, pattern, score and anomaly. Streamed records also carry finalized.
- **Change event** compares adjacent processed readings in the same case. The first row supplies a baseline. A changed signal is displayed as previous → current. No zero-change row is added to the change log.
- **Checkpoint** contains training and held-out IDs, two scalers, the forest, the SVM and recent training features.

## 8. API and event contracts

| Interface | Contract |
|---|---|
| GET https://api.vitaldb.net/cases | Maps caseid to de-identified subjectid |
| GET https://api.vitaldb.net/trks | Track catalog mapping case and signal to track ID |
| GET https://api.vitaldb.net/{tid} | Time and value samples for one track |
| Kafka 127.0.0.1:19092 | Topic patient-data-topic, case ID key, JSON object with replay UUID, rows and end boolean |
| http://127.0.0.1:8501 | Local dashboard |

The stream assumes contiguous, ordered, cleaned rows. An end marker closes the remaining provisional decisions. Each replay has a separate output directory. No external notification service is configured.

## 9. Key algorithms

1. Keep the last nonzero value per second. Fill forward and then backward within case, using a global median only for entirely absent channels. Inspect data/coverage.csv before interpreting a case.
2. For each signal use the current value, first difference, mean and sample standard deviation over the inclusive five-second lookback. This gives 36 features.
3. Hold out 30% of case IDs with seed 42. Skip duplicate training IDs and cases shorter than seven rows. Keep forest scaling fixed for existing trees. Grow from 100 trees by at least one per new case, using one per 50 rows. Update the SVM scaler cumulatively and refit on up to 10,000 rows from ten recent cases.
4. A negative raw model decision counts as a vote. At least 60 suspicious seconds from either model in a 100-row window give the entire window a sequence vote. Two votes flag a second. One vote also flags it if the mean raw decision is below −0.1.
5. The case threshold is exceeded if either individual model flags over 30% or sequence coverage exceeds 20%. This is independent of the selected point detector. SVM display normalization uses the current case range.
6. Revisit the most recent 99 seconds when new data arrives. Group new flags into one on-screen notification per refresh. Historical values accompanying a flag show context and cannot establish which feature caused it.

## 10. Privacy and limitations

Keep model files, exports and source data local. Load only trusted checkpoints. The dashboard is unauthenticated and intended for loopback access. Review [VitalDB dataset terms](https://vitaldb.net/dataset/?query=overview) before redistribution. The playback uses previously recorded and imputed data. Case 32 has sparse arterial pressure readings. No clinical alerting or validated diagnostic accuracy is claimed.

## 11. Agent instructions and development guide

| Files | Responsibility |
|---|---|
| download.py, prepare.py | Source tracks, manifest and coverage |
| detector.py, spark_run.py | Shared feature and voting rules, baseline |
| incremental.py | Training state and held-out predictions |
| broker.sh, setup_stream.sh, stream.py | Dependencies, Kafka and Spark |
| alerts.py, dashboard.py | Change events, notifications and plots |
| test_*.py, verify.py, verify_replay.py | Unit tests and replay comparisons |

Read [agent.md](agent.md) for development priorities and conventions. The Makefile provides test, download, prepare, train, broker, consumer, dashboard and replay commands. GitHub Actions runs synthetic unit tests on pushes and pull requests.

Run from BIGDATA. See [README](README.md) for first-time setup. Start each long-running service once in its own terminal.

```sh
.venv/bin/python -m unittest
.venv/bin/python incremental.py
bash broker.sh
.venv/bin/python stream.py consume
.venv/bin/python -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8501
.venv/bin/python stream.py produce --case 10 --limit 600
```

Keep held-out cases isolated. Test changes to temporal rules across micro-batch boundaries. Compare complete replays with the same model version before interpreting changes in flag counts.

## 12. Milestones

- [x] Download and prepare the nine-channel VitalDB sample.
- [x] Compare pandas and Spark batch features and decisions.
- [x] Train incrementally and replay held-out cases through Kafka.
- [x] Compare all 45,899 streamed held-out readings with offline predictions. The hybrid model flagged 256 seconds.
- [x] Display per-second changes, detector alerts, provisional status and case-level warnings.
- [ ] Add independent ground-truth annotation and evaluation.
- [ ] Test longer deployments with bounded storage and source-gap indicators.
- [ ] Evaluate cloud deployment separately if needed.

## Delivery stages

| Stage | Delivered behavior | Remaining work |
|---|---|---|
| M1 Foundation | API acquisition, manifest, preprocessing and patient lookup | Broader coverage analysis |
| M2 Models | Batch baseline and incremental checkpoints | Independent annotated evaluation |
| M3 Streaming | Kafka producer, Spark consumer, case snapshots and offset checkpoints | Longer durability and load tests |
| M4 Interface | Patient-specific pop-ups, before/after values, responsive plots and CSV export | Usability feedback |
| M5 Sharing | Local service commands, Git exclusions and CI definition | First Git commit and chosen repository |

## Deployment choice

Run the complete demo on the local Mac using make targets. GitHub holds source and runs checks when the repository is published. Cloud deployment is optional and has not been performed. The dashboard and broker bind to loopback.

## Product scope

The friend's dump.md supplied a specification structure. VitalDB retains its healthcare research workflow. Photo uploads, face clustering, trips and iOS screens belong to the reference app. Future additions should support patient identification, clear alerts and reproducible replay.

# Thesis, résumé and implementation alignment

The project title **Scalable Real-Time Patient Monitoring System** follows the supplied résumé. The technical reference is the supplied thesis, *Real-Time Anomaly Detection in Patient Vitals on Big Data Using Apache Spark* (2024–2025). Neither source PDF is committed: the documents contain personal information. Page references below use printed thesis pages; PDF page numbers are eleven higher.

## Report-to-code map

| Thesis reference | Report description | Repository implementation / difference |
| --- | --- | --- |
| §3.1, p.24 | VitalDB dataset: 6,388 procedures; rich synchronized tracks | API-driven ten-case convenience sample, not a full-dataset experiment |
| §3.3, p.26 | Per-case API retrieval, one-second sampling | `download.py`, `prepare.py`; manifest and raw coverage retained locally |
| §3.4, pp.26–27 | Zero/missing-value handling; forward/backward fill and median fallback | Last valid nonzero sample per second, case fills, global nonzero median fallback; artifacts retained |
| §3.5.1, pp.27–28 | Correlation filtering at threshold 0.8 | Correlation audit in `thesis_eval.py`; production nine-channel detector does not drop correlated features |
| Table 3.1, p.28 | Ten primary features and alternates, including INCO2 | Main path uses the nine channels in the supplied code, excluding INCO2; optional expanded-channel experiments are separate |
| §3.5.3, p.29; §4.2, p.36 | Lag, rolling mean/std; lookback 5 | 36 features; inclusive `[t-5,t]` contains up to six one-second readings |
| §3.7, pp.30–32 | Isolation Forest and One-Class SVM | scikit-learn models; forest contamination .01, SVM nu .005 and gamma .001 in incremental path |
| §4.3, pp.37–39 | Case-wise training, running scaling, growing forest, last-ten-case SVM history | `incremental.py`; fixed forest coordinate system, cumulative SVM scaler with .1 scale floor, 10,000-row cap |
| §4.4, pp.39–42 | Point and multivariate sequence anomalies | `detector.combine`; two model votes plus sequence vote; 100-point windows with >=60 suspicious seconds |
| §3.8, pp.32–33; §4.5, pp.42–47 | Kafka batches of ten records, Spark streaming, GCS/Dataproc | Kafka/Spark replay runs locally; scikit-learn scoring is on the Spark driver; no current Dataproc cluster |
| Table 4.1, p.48 | Model evaluation metrics | Retained as thesis references, not claimed as replicated results |
| Ch.6, pp.50–51 | Generalizability, interpretability and deployment limitations | Recorded replay, imputation caveats, independent validation and production operations remain limitations |

The thesis prose says "more than 60" for sequence windows; this code and the original implementation use `>=60`. That boundary is documented explicitly. Sequence labels need later observations, so the latest 99 streaming decisions remain provisional until enough context arrives or replay ends.

## Table 4.1: thesis-reported results only

| Model | Precision | Recall | F1 | ROC AUC | PR AUC |
| --- | --- | --- | --- | --- | --- |
| Isolation Forest | 0.88 | 0.87 | 0.87 | 0.85 | 0.87 |
| One-Class SVM | 0.86 | 0.82 | 0.84 | 0.82 | 0.83 |
| Hybrid | 0.95 | 0.94 | 0.94 | 0.95 | 0.96 |

The original annotation file, original case selection and complete cloud experiment artifacts are unavailable here. These values must not be used as measured accuracy of the ten-case reconstruction. Rule-derived reference labels in `thesis_eval.py` provide a separate descriptive comparison and are not clinician ground truth. Replay/offline parity checks measure implementation agreement rather than predictive accuracy.

## Résumé description and evidence boundaries

The résumé describes a distributed Kafka/Spark pipeline, time-series feature extraction, anomaly scores, Dataproc deployment, processing 2.8M+ records across 6,388 cases, and latency below one second per patient. The repository implements the streaming and model workflow on a smaller sample and adds a hosted reviewer interface. It does not contain an independently reproducible full-cohort or sub-second latency benchmark. The thesis's dataset-level scale is not evidence that this sample processed that scale.

Describe the available implementation as: **a Kafka and Spark Structured Streaming pipeline for recorded patient-vital replay, temporal feature extraction and hybrid anomaly detection, with a responsive reviewer dashboard and persistent acknowledgment workflow.** Describe the current hosting as Vercel plus Supabase with local processing. Treat Dataproc as the thesis deployment, not the current deployment.

## Extensions beyond the report

React/TypeScript, FastAPI publishing, Supabase reviewer authentication and RLS, durable Concern addressed actions, grouped notifications, responsive patient cards and Vercel/GitHub automatic deployment are later project extensions. The original Streamlit dashboard remains available locally. No diagnosis, intervention recommendation, calibrated patient risk or clinical validation is implied by a red card.

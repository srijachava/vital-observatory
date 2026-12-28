# VitalDB development guide

Read VitalDB.md for the project specification and README.md for setup.

## Priorities

1. Preserve patient identity. subjectid is the de-identified patient ID and caseid identifies a procedure. Display both on alerts. Show unavailable for missing mappings.
2. Preserve the held-out split and avoid learning from replay cases.
3. Keep temporal state within each case and replay. Verify window behavior across batches and restarts.
4. Keep the dashboard usable at phone widths and distinguish recent provisional predictions.
5. Keep local execution reproducible without cloud billing.

## Code conventions

Use descriptive Python functions and type hints on new public interfaces. Keep numerical logic outside dashboard.py. Test algorithm and event changes with small synthetic inputs. Use deterministic random seeds for reproducible experiments.

An alert should include subjectid, caseid, detector, elapsed seconds and changed readings. Changes are context for the model decision. Preserve the research status of the interface.

## Commands

Run make test before completing algorithm changes. Use make broker, make consumer and make dashboard in separate terminals, then make replay. Use verify_replay.py after a complete replay with the matching model.

## Files and publishing

Do not commit data/, outputs/, .venv/, credentials or local model checkpoints. GitHub Actions runs synthetic unit tests without patient data or a broker. Keep secrets outside source files.

## Established decisions

The current implementation uses Python, Streamlit, scikit-learn, Spark Structured Streaming and Kafka locally. Refer to VitalDB.md for thresholds and sampling. Document intentional algorithm changes and assess their effect on offline and replay predictions.

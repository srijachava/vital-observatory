PYTHON ?= .venv/bin/python

.PHONY: test download prepare train extend ablation broker consumer dashboard replay
test:
	$(PYTHON) -m unittest discover -v
download:
	$(PYTHON) download.py --cases 10
prepare:
	$(PYTHON) prepare.py
extend:
	$(PYTHON) extend.py --preset cohort77
ablation:
	$(PYTHON) v2_pipeline.py
train:
	$(PYTHON) incremental.py
broker:
	bash broker.sh
consumer:
	$(PYTHON) stream.py consume
dashboard:
	$(PYTHON) -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
replay:
	$(PYTHON) stream.py produce --case 10 --limit 600

.PHONY: web-install web-build api
web-install:
	npm ci --prefix web
web-build:
	npm run build --prefix web
api:
	$(PYTHON) -m uvicorn backend.main:app --host 127.0.0.1 --port 8600

.PHONY: replay-all patients web-cloud-build
replay-all:
	$(PYTHON) stream.py produce --all-patients --limit 600
patients:
	$(PYTHON) patients.py
web-cloud-build:
	npm run build:cloud --prefix web

.PHONY: install run web streamlit test clean docker-build docker-push deploy

PROJECT_ID = hogar-confianza
REGION = us-central1
REPO = hogar-confianza
IMAGE = $(REGION)-docker.pkg.dev/$(PROJECT_ID)/$(REPO)/hogar-confianza
TAG = latest
SERVICE_NAME = hogar-confianza
VENV = .venv
PYTHON = $(VENV)/bin/python
STREAMLIT = $(VENV)/bin/streamlit
ADK = $(VENV)/bin/adk
PIP = $(VENV)/bin/pip
UVICORN = $(VENV)/bin/uvicorn
PYTEST = $(VENV)/bin/pytest

install:
	$(PIP) install -e .
	$(PIP) install "mcp[cli]" uvicorn

run:
	$(PYTHON) run.py

web:
	$(ADK) web .

playground:
	$(UVICORN) hogar_confianza.fast_api_app:app --host 0.0.0.0 --port 8080 --reload

mcp-server:
	$(PYTHON) -m hogar_confianza.mcp_server.server

streamlit-run:
	$(STREAMLIT) run app.py

docker-build:
	docker build -t $(IMAGE):$(TAG) .

docker-push:
	docker push $(IMAGE):$(TAG)

deploy:
	gcloud run deploy $(SERVICE_NAME) \
		--image $(IMAGE):$(TAG) \
		--region $(REGION) \
		--port 8080 \
		--allow-unauthenticated

deploy-with-env:
	gcloud run deploy $(SERVICE_NAME) \
		--image $(IMAGE):$(TAG) \
		--region $(REGION) \
		--port 8080 \
		--allow-unauthenticated \
		--set-env-vars "$$(cat .env.api-key)"

test:
	$(PYTEST) tests/ -v

clean:
	rm -rf __pycache__ .venv artifacts/ *.egg-info

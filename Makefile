PYTHON ?= $(shell command -v python3.13 || command -v python3)

.PHONY: setup test dev-adk dev-backend dev-frontend

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt
	cd backend && go mod tidy
	cd frontend && npm install

test:
	.venv/bin/pytest -v
	cd backend && go test -v -race ./...
	cd frontend && npx vue-tsc --noEmit && npm run build

dev-adk:
	SESSION_SERVICE_URI=$${SESSION_SERVICE_URI:-sqlite:///./data/adk_sessions.db} PORT=8000 .venv/bin/uvicorn main:app --reload --host 0.0.0.0 --port 8000

dev-backend:
	cd backend && PORT=8080 DB_DRIVER=sqlite DB_DSN=../data/farma_planner.db ADK_BASE_URL=http://localhost:8000 ADK_APP_NAME=app go run ./cmd/api

dev-frontend:
	cd frontend && npm run dev
